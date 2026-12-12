source("R/modules/dashboard.R")
source("R/modules/transactions.R")

run_finance_app <- function(workbook_path = NULL, python_path = NULL, host = "127.0.0.1", port = 7878) {
  if (!requireNamespace("shiny", quietly = TRUE)) {
    stop("The shiny R package is required")
  }

  ui <- shiny::fluidPage(
    shiny::titlePanel("Local Finance Dashboard"),
    shiny::sidebarLayout(
      shiny::sidebarPanel(
        shiny::textInput("workbook", "Workbook path", value = workbook_path %||% ""),
        shiny::actionButton("refresh", "Refresh from workbook"),
        shiny::selectInput("month", "Month", choices = c("All"), selected = "All"),
        shiny::selectInput("category", "Category", choices = c("All"), selected = "All")
      ),
      shiny::mainPanel(
        shiny::uiOutput("qualityWarnings"),
        shiny::fluidRow(
          shiny::column(4, shiny::h3("Income"), shiny::textOutput("income")),
          shiny::column(4, shiny::h3("Expenses"), shiny::textOutput("expenses")),
          shiny::column(4, shiny::h3("Net"), shiny::textOutput("net"))
        ),
        shiny::tableOutput("ledgerTable")
      )
    )
  )

  server <- function(input, output, session) {
    snapshot <- shiny::reactiveVal(NULL)

    load_snapshot <- function() {
      path <- trimws(input$workbook)
      if (!nzchar(path) || !file.exists(path)) {
        snapshot(list(transactions = list(), issues = list(
          list(code = "missing_workbook", severity = "error", message = "Select an existing local workbook")
        )))
        return(invisible(NULL))
      }
      snapshot(read_finance_snapshot(path, python_path = python_path))
    }

    shiny::observeEvent(input$refresh, load_snapshot(), ignoreNULL = FALSE)

    rows <- shiny::reactive({
      current <- snapshot()
      if (is.null(current)) return(normalize_ledger_rows(list(transactions = list())))
      normalize_ledger_rows(current)
    })

    shiny::observe({
      current_rows <- rows()
      months <- c("All", sort(unique(current_rows$month %||% character())))
      categories <- c("All", sort(unique(current_rows$category %||% character())))
      shiny::updateSelectInput(session, "month", choices = months)
      shiny::updateSelectInput(session, "category", choices = categories)
    })

    filtered_rows <- shiny::reactive({
      current <- rows()
      if (input$month != "All") current <- current[current$month == input$month, , drop = FALSE]
      if (input$category != "All") current <- current[current$category == input$category, , drop = FALSE]
      current
    })

    output$income <- shiny::renderText({ format(sum(filtered_rows()$income, na.rm = TRUE), big.mark = ",", scientific = FALSE) })
    output$expenses <- shiny::renderText({ format(sum(filtered_rows()$expenses, na.rm = TRUE), big.mark = ",", scientific = FALSE) })
    output$net <- shiny::renderText({
      income <- sum(filtered_rows()$income, na.rm = TRUE)
      expenses <- sum(filtered_rows()$expenses, na.rm = TRUE)
      format(income - expenses, big.mark = ",", scientific = FALSE)
    })

    output$qualityWarnings <- shiny::renderUI({
      current <- snapshot()
      if (is.null(current)) return(NULL)
      warnings <- dashboard_quality_warnings(current)
      if (!length(warnings)) return(shiny::p("No data-quality warnings."))
      shiny::tagList(lapply(warnings, function(issue) shiny::div(class = "alert alert-warning",
        paste(issue$code %||% "issue", ":", issue$message %||% "Review required"))))
    })

    output$ledgerTable <- shiny::renderTable({
      current <- filtered_rows()
      if (!nrow(current)) return(data.frame())
      current[c("source_sheet", "source_row", "date", "description", "category", "income", "expenses")]
    }, bordered = TRUE, striped = TRUE)

    if (nzchar(workbook_path %||% "")) shiny::isolate(load_snapshot())
  }

  shiny::shinyApp(ui, server, options = list(host = host, port = port, launch.browser = FALSE))
}

if (sys.nframe() == 0) {
  args <- commandArgs(trailingOnly = TRUE)
  workbook <- if (length(args)) args[[1]] else NULL
  run_finance_app(workbook)
}
