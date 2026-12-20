.finance_app_file <- local({
  arguments <- commandArgs(trailingOnly = FALSE)
  script_argument <- grep("^--file=", arguments, value = TRUE)
  if (length(script_argument)) {
    sub("^--file=", "", script_argument[[1]])
  } else {
    frames <- sys.frames()
    source_files <- vapply(frames, function(frame) {
      value <- frame$ofile
      if (is.null(value) || !length(value)) "" else as.character(value[[1]])
    }, character(1))
    source_files <- source_files[nzchar(source_files)]
    if (!length(source_files)) stop("Could not determine the path to R/app.R", call. = FALSE)
    source_files[[length(source_files)]]
  }
})
.finance_app_file <- normalizePath(path.expand(.finance_app_file), winslash = "/", mustWork = TRUE)
source(file.path(dirname(.finance_app_file), "modules", "python_bridge.R"))
.finance_repo_root <- finance_repo_root(.finance_app_file)
source(file.path(.finance_repo_root, "R", "modules", "dashboard.R"))
source(file.path(.finance_repo_root, "R", "modules", "transactions.R"))
source(file.path(.finance_repo_root, "R", "modules", "editor.R"))
source(file.path(.finance_repo_root, "R", "modules", "import_review.R"))
source(file.path(.finance_repo_root, "R", "modules", "classification.R"))

run_finance_app <- function(workbook_path = NULL, python_path = NULL, host = "127.0.0.1", port = 7878) {
  repo_root <- .finance_repo_root
  initial_workbook <- workbook_path
  if (!is.null(initial_workbook) && nzchar(initial_workbook)) {
    initial_workbook <- path.expand(initial_workbook)
    is_absolute <- grepl("^(/|[A-Za-z]:[/\\\\]|\\\\\\\\)", initial_workbook, perl = TRUE)
    if (!is_absolute) initial_workbook <- file.path(repo_root, initial_workbook)
  }

  if (!requireNamespace("shiny", quietly = TRUE)) {
    stop("The shiny R package is required")
  }

  ui <- shiny::fluidPage(
    shiny::titlePanel("Local Finance Dashboard"),
    shiny::sidebarLayout(
      shiny::sidebarPanel(
        shiny::textInput("workbook", "Workbook path", value = initial_workbook %||% ""),
        shiny::actionButton("refresh", "Refresh from workbook"),
        shiny::selectInput("month", "Month", choices = c("All"), selected = "All"),
        shiny::selectInput("category", "Category", choices = c("All"), selected = "All"),
        shiny::hr(),
        shiny::textInput("statement", "Selected M-Pesa PDF"),
        shiny::actionButton("stageImport", "Preview selected statement"),
        shiny::numericInput("editRow", "Edit source row", value = 4, min = 1),
        shiny::textInput("editDescription", "New description", value = ""),
        shiny::textInput("editCategory", "New category", value = ""),
        shiny::numericInput("editIncome", "Income", value = NA, step = 0.01),
        shiny::numericInput("editExpenses", "Expenses", value = NA, step = 0.01),
        shiny::actionButton("stageEdit", "Stage transaction edit"),
        shiny::selectInput("purposeReview", "Purpose leaf review", choices = c("Unassigned")),
        shiny::selectInput("merchantReview", "Merchant context", choices = c("Unassigned")),
        shiny::checkboxGroupInput("tagReview", "Independent tags", choices = c()),
        shiny::checkboxInput("confirmApply", "I reviewed the preview and confirm apply", FALSE),
        shiny::actionButton("applyChange", "Apply approved change")
      ),
      shiny::mainPanel(
        shiny::uiOutput("qualityWarnings"),
        shiny::h3("Classification review"),
        shiny::tableOutput("classificationReview"),
        shiny::h3("Reviewed change preview"),
        shiny::verbatimTextOutput("changePreview"),
        shiny::textOutput("applyResult"),
        shiny::h3("Classification analytics"),
        shiny::textOutput("foodShareAnalytics"),
        shiny::textOutput("clusterAnalytics"),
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
    stagedPreview <- shiny::reactiveVal(NULL)
    applyStatus <- shiny::reactiveVal("")

    load_snapshot <- function() {
      path <- trimws(input$workbook)
      if (!nzchar(path) || !file.exists(path)) {
        snapshot(list(transactions = list(), issues = list(
          list(code = "missing_workbook", severity = "error", message = "Select an existing local workbook")
        )))
        return(invisible(NULL))
      }
      snapshot(read_finance_snapshot(path, python_path = python_path, repo_root = repo_root))
    }

    shiny::observeEvent(input$refresh, load_snapshot(), ignoreNULL = FALSE)

    shiny::observeEvent(input$stageImport, {
      workbook <- trimws(input$workbook)
      statement <- trimws(input$statement)
      preview <- stage_statement_import(statement, workbook,
        preview_bridge = function(statement_path, workbook_path) {
          python_stage_statement_import(statement_path, workbook_path, python_path, repo_root)
        })
      stagedPreview(preview)
      applyStatus("")
    })

    shiny::observeEvent(input$stageEdit, {
      workbook <- trimws(input$workbook)
      changes <- list()
      if (nzchar(trimws(input$editDescription))) changes$Description <- trimws(input$editDescription)
      if (nzchar(trimws(input$editCategory))) changes$Category <- trimws(input$editCategory)
      if (!is.na(input$editIncome)) changes$Income <- input$editIncome
      if (!is.na(input$editExpenses)) changes$Expenses <- input$editExpenses
      if (!length(changes)) {
        applyStatus("No editable fields were provided")
        return(invisible(NULL))
      }
      preview <- stage_ledger_edits(workbook, list(list(
        source_sheet = "January",
        source_row = as.integer(input$editRow),
        changes = changes
      )), preview_bridge = function(workbook_path, edits) {
        python_preview_edits(workbook_path, edits, python_path, repo_root)
      })
      stagedPreview(preview)
      applyStatus("")
    })

    shiny::observeEvent(input$applyChange, {
      preview <- stagedPreview()
      if (is.null(preview)) {
        applyStatus("Stage a preview before apply")
        return(invisible(NULL))
      }
      result <- apply_reviewed_change(trimws(input$workbook), preview,
        isTRUE(input$confirmApply),
        apply_bridge = function(workbook_path, reviewed_preview, confirmed) {
          python_apply_preview(workbook_path, reviewed_preview, confirmed, python_path, repo_root)
        })
      applyStatus(result$message)
      if (isTRUE(result$success)) {
        stagedPreview(NULL)
        load_snapshot()
      }
    })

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

    output$classificationReview <- shiny::renderTable({
      current <- snapshot()
      if (is.null(current)) return(data.frame())
      rows <- classification_review_rows(current)
      if (!nrow(rows)) return(data.frame())
      rows[c("transaction_id", "source_sheet", "source_row", "purpose_path", "merchant", "assignment_method", "review_status", "exception_reason")]
    }, bordered = TRUE, striped = TRUE)

    output$changePreview <- shiny::renderText({
      preview <- stagedPreview()
      if (is.null(preview)) return("No staged preview")
      diff <- render_change_diff(preview)
      if (!length(diff)) {
        issues <- paste(vapply(preview$issues %||% list(), function(issue) {
          paste0(issue$code %||% "issue", ": ", issue$message %||% "")
        }, character(1)), collapse = "\n")
        return(if (nzchar(issues)) issues else "Preview contains no proposed rows")
      }
      paste(vapply(diff, function(change) {
        paste0(change$destination_sheet, " | Before: ", paste(names(change$before), change$before, sep = "=", collapse = ", "),
          " | After: ", paste(names(change$after), change$after, sep = "=", collapse = ", "),
          " | ", change$category_rationale,
          if (change$duplicate_candidate) " | Duplicate decision required" else "")
      }, character(1)), collapse = "\n")
    })

    output$applyResult <- shiny::renderText({ applyStatus() })

    output$foodShareAnalytics <- shiny::renderText({
      "Food share: refresh through the validated approved Purpose/Flow labels."
    })

    output$clusterAnalytics <- shiny::renderText({
      "Provisional exploration only; clusters are not taxonomy labels or import decisions."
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
