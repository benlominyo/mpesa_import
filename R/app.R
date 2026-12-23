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
source(file.path(.finance_repo_root, "R", "modules", "trends.R"))
source(file.path(.finance_repo_root, "R", "modules", "theme.R"))

run_finance_app <- function(workbook_path = NULL, python_path = NULL, host = "127.0.0.1", port = 7878) {
  repo_root <- .finance_repo_root
  initial_workbook <- workbook_path
  if (!is.null(initial_workbook) && nzchar(initial_workbook)) {
    initial_workbook <- resolve_repo_path(initial_workbook, repo_root)
  }

  if (!requireNamespace("shiny", quietly = TRUE)) {
    stop("The shiny R package is required")
  }

  ui <- shiny::fluidPage(
    matte_head(repo_root),
    shiny::titlePanel("Local Finance Dashboard"),
    shiny::sidebarLayout(
      shiny::sidebarPanel(
        shiny::textInput("workbook", "Workbook path", value = initial_workbook %||% ""),
        shiny::actionButton("refresh", "Refresh from workbook"),
        shiny::selectInput("month", "Month", choices = c("All"), selected = "All"),
        shiny::selectInput("category", "Category", choices = c("All"), selected = "All"),
        shiny::hr(),
        shiny::h3("Local spending analytics"),
        shiny::uiOutput("analyticsControls")
      ),
      shiny::mainPanel(
        shiny::uiOutput("qualityWarnings"),
        shiny::h3("Classification analytics"),
        shiny::verbatimTextOutput("foodShareAnalytics"),
        shiny::verbatimTextOutput("clusterAnalytics"),
        shiny::tableOutput("clusterSummaryTable"),
        shiny::uiOutput("clusterDrilldownControl"),
        shiny::tableOutput("clusterMemberRows"),
        shiny::fluidRow(
          shiny::column(4, shiny::h3("Income"), shiny::textOutput("income")),
          shiny::column(4, shiny::h3("Expenses"), shiny::textOutput("expenses")),
          shiny::column(4, shiny::h3("Net"), shiny::textOutput("net"))
        ),
        shiny::h3("Trends"),
        shiny::helpText("Monthly totals with a trailing 3-month expense average. Follows the Month and Category filters."),
        shiny::tableOutput("trendTotals"),
        shiny::h4("Unusual expenses"),
        shiny::helpText("Unusual = far above the month's typical expense (robust z-score over 3.5). Months with fewer than 5 expenses are skipped."),
        shiny::tableOutput("trendUnusual"),
        shiny::tableOutput("ledgerTable")
      )
    )
  )

  server <- function(input, output, session) {
    typed_workbook <- function() resolve_repo_path(input$workbook, repo_root)
    snapshot <- shiny::reactiveVal(NULL)
    foodShareReport <- shiny::reactiveVal(NULL)
    clusterReport <- shiny::reactiveVal(NULL)
    clusterMemberRows <- shiny::reactiveVal(NULL)
    analyticsStatus <- shiny::reactiveVal("Mapping required: choose a period, a Purpose subtree, and four distinct Flow meanings.")
    load_snapshot <- function() {
      path <- typed_workbook()
      if (!nzchar(path) || !file.exists(path)) {
        foodShareReport(NULL)
        clusterReport(NULL)
        clusterMemberRows(NULL)
        analyticsStatus("Mapping required: choose a period, a Purpose subtree, and four distinct Flow meanings.")
        snapshot(list(transactions = list(), issues = list(
          list(code = "missing_workbook", severity = "error", message = "Select an existing local workbook")
        )))
        return(invisible(NULL))
      }
      current <- read_finance_snapshot(path, python_path = python_path, repo_root = repo_root)
      snapshot(current)
      foodShareReport(NULL)
      clusterReport(NULL)
      clusterMemberRows(NULL)
      analyticsStatus("Mapping required: choose a period, a Purpose subtree, and four distinct Flow meanings.")
    }

    shiny::observeEvent(input$refresh, load_snapshot(), ignoreNULL = FALSE)

    output$analyticsControls <- shiny::renderUI({
      current <- snapshot()
      if (is.null(current)) return(shiny::p("Mapping required: load a local workbook first."))
      periods <- analytics_period_choices(current)
      purpose_choices <- analytics_active_purpose_choices(current)
      flow_choices <- analytics_active_flow_choices(current)
      shiny::tagList(
        shiny::selectInput("analyticsPeriod", "Year-month", choices = c("Select period" = "", stats::setNames(periods, periods))),
        shiny::selectInput("foodPurposeRoot", "Food Purpose subtree", choices = c("Select Purpose" = "", purpose_choices)),
        shiny::helpText("Choose the Purpose node whose active descendants make up the Food numerator."),
        shiny::selectInput("flowExpense", "Flow meaning: expense", choices = c("Select Flow ID" = "", flow_choices)),
        shiny::selectInput("flowIncome", "Flow meaning: income", choices = c("Select Flow ID" = "", flow_choices)),
        shiny::selectInput("flowTransfer", "Flow meaning: transfer", choices = c("Select Flow ID" = "", flow_choices)),
        shiny::selectInput("flowRefund", "Flow meaning: refund", choices = c("Select Flow ID" = "", flow_choices)),
        shiny::numericInput("clusterCount", "Provisional cluster count", value = 3, min = 2, step = 1),
        shiny::selectInput("clusterFeatureMode", "Cluster features", choices = c(
          "Text and merchant patterns" = "text_merchant",
          "Spending pattern (text + scaled amounts)" = "spending_pattern"
        )),
        shiny::actionButton("runAnalytics", "Run local analytics")
      )
    })

    shiny::observeEvent(input$runAnalytics, {
      current <- snapshot()
      if (is.null(current)) {
        analyticsStatus("Mapping required: load a local workbook and select its analytics controls.")
        foodShareReport(NULL)
        clusterReport(NULL)
        return(invisible(NULL))
      }
      flow_selections <- list(
        expense = input$flowExpense %||% "",
        income = input$flowIncome %||% "",
        transfer = input$flowTransfer %||% "",
        refund = input$flowRefund %||% ""
      )
      selection <- analytics_request_validation(current, input$analyticsPeriod,
        input$foodPurposeRoot, flow_selections, input$clusterCount, input$clusterFeatureMode)
      if (!isTRUE(selection$valid)) {
        analyticsStatus(paste("Mapping required:", selection$reason))
        foodShareReport(NULL)
        clusterReport(NULL)
        clusterMemberRows(NULL)
        return(invisible(NULL))
      }

      workbook <- typed_workbook()
      analyticsStatus("Running validated local reports…")
      food <- tryCatch(python_food_share_report(workbook, selection$period,
        selection$food_purpose_ids, selection$flow_mapping, python_path, repo_root),
        error = function(error) {
          shiny::showNotification(paste("Food analytics failed:", conditionMessage(error)), type = "error")
          list(period = selection$period, suppressed_reason =
            "Food analytics unavailable; check the workbook and local Python setup, then retry.")
        })
      clusters <- tryCatch(python_cluster_report(workbook, selection$period,
        selection$n_clusters, selection$feature_mode, selection$random_state, python_path, repo_root),
        error = function(error) {
          shiny::showNotification(paste("Cluster analytics failed:", conditionMessage(error)), type = "error")
          list(period = selection$period, chosen_cluster_count = selection$n_clusters,
            random_state = selection$random_state, feature_mode = selection$feature_mode,
            provisional = TRUE, quality = NA_real_, stability = NA_real_, aggregate_descriptors = list(),
            suppressed_reason = "Cluster analytics unavailable; check the workbook and local Python setup, then retry.",
            source_fingerprint = "")
        })

      if (!identical(as.character(food$source_fingerprint %||% ""), as.character(current$fingerprint %||% "")) ||
          !identical(as.character(clusters$source_fingerprint %||% ""), as.character(current$fingerprint %||% ""))) {
        food$suppressed_reason <- "The workbook changed during analytics; refresh the snapshot and rerun."
        clusters$suppressed_reason <- "The workbook changed during analytics; refresh the snapshot and rerun."
        clusters$aggregate_descriptors <- list()
        clusters$source_fingerprint <- ""
      }
      foodShareReport(food)
      clusterReport(clusters)
      clusterMemberRows(NULL)
      analyticsStatus("")
    }, ignoreInit = TRUE)

    output$clusterDrilldownControl <- shiny::renderUI({
      report <- clusterReport()
      if (is.null(report)) return(NULL)
      summary <- dashboard_cluster_summary(report)
      descriptors <- dashboard_cluster_descriptor_table(summary)
      if (nzchar(summary$suppressed_reason) || !nrow(descriptors)) {
        return(shiny::p(summary$suppressed_reason %||% "No clusters are available for drill-down."))
      }
      labels <- paste0(descriptors$provisional_cluster_id, " (", descriptors$member_count, " rows)")
      shiny::tagList(
        shiny::selectInput("clusterDrilldown", "Inspect one provisional cluster",
          choices = stats::setNames(descriptors$provisional_cluster_id, labels)),
        shiny::actionButton("viewClusterMembers", "View selected local members")
      )
    })

    shiny::observeEvent(input$viewClusterMembers, {
      report <- clusterReport()
      current <- snapshot()
      if (is.null(report) || is.null(current) || !nzchar(input$clusterDrilldown %||% "")) {
        clusterMemberRows(NULL)
        return(invisible(NULL))
      }
      rows <- tryCatch(python_cluster_members(typed_workbook(), report$period,
        report$chosen_cluster_count, report$feature_mode, input$clusterDrilldown,
        report$source_fingerprint, report$random_state, python_path, repo_root),
        error = function(error) NULL)
      clusterMemberRows(rows)
    }, ignoreInit = TRUE)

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

    # Totals, tiles and unusual rows come from finance_workflow.trends, the code the web app uses too.
    trends <- shiny::reactive({
      current <- snapshot()
      if (is.null(current$python_snapshot)) return(list(totals = data.frame(income = numeric(), expenses = numeric(),
        net = numeric()), unusual = data.frame()))
      finance_trends(current$python_snapshot, month = input$month, category = input$category)
    })
    kes_total <- function(column) format(sum(trends()$totals[[column]]), big.mark = ",", scientific = FALSE)
    output$income <- shiny::renderText(kes_total("income"))
    output$expenses <- shiny::renderText(kes_total("expenses"))
    output$net <- shiny::renderText(kes_total("net"))

    output$foodShareAnalytics <- shiny::renderText({
      report <- foodShareReport()
      if (is.null(report)) return(analyticsStatus())
      dashboard_food_share_text(dashboard_food_share_summary(report))
    })

    output$clusterAnalytics <- shiny::renderText({
      report <- clusterReport()
      if (is.null(report)) return("Provisional clustering: run analytics after the period, Purpose subtree, Flow mapping, count, and feature mode are selected.")
      dashboard_cluster_summary_text(dashboard_cluster_summary(report))
    })

    output$clusterSummaryTable <- shiny::renderTable({
      report <- clusterReport()
      if (is.null(report)) return(data.frame())
      dashboard_cluster_descriptor_table(dashboard_cluster_summary(report))
    }, bordered = TRUE, striped = TRUE)

    output$clusterMemberRows <- shiny::renderTable({
      member_rows <- clusterMemberRows()
      if (is.null(member_rows)) return(data.frame())
      member_rows
    }, bordered = TRUE, striped = TRUE)

    output$qualityWarnings <- shiny::renderUI({
      current <- snapshot()
      if (is.null(current)) return(NULL)
      warnings <- dashboard_quality_warnings(current)
      if (!length(warnings)) return(shiny::p("No data-quality warnings."))
      shiny::tagList(lapply(warnings, function(issue) shiny::div(class = "alert alert-warning",
        paste(issue$code %||% "issue", ":", issue$message %||% "Review required"))))
    })

    output$trendTotals <- shiny::renderTable({
      totals <- trends()$totals
      if (!nrow(totals)) return(data.frame())
      totals
    }, bordered = TRUE, striped = TRUE, na = "")

    output$trendUnusual <- shiny::renderTable({
      unusual <- trends()$unusual
      if (!nrow(unusual)) return(data.frame(note = "No unusual expenses in the selected rows."))
      unusual
    }, bordered = TRUE, striped = TRUE)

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
