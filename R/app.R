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
    initial_workbook <- resolve_repo_path(initial_workbook, repo_root)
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
        shiny::actionButton("stageImportDecisions", "Stage reviewed import decisions"),
        shiny::selectInput("editSheet", "Edit source sheet", choices = character()),
        shiny::numericInput("editRow", "Edit source row", value = 4, min = 1),
        shiny::textInput("editDescription", "New description", value = ""),
        shiny::textInput("editCategory", "New category", value = ""),
        shiny::numericInput("editIncome", "Income", value = NA, step = 0.01),
        shiny::numericInput("editExpenses", "Expenses", value = NA, step = 0.01),
        shiny::actionButton("stageEdit", "Stage transaction edit"),
        shiny::checkboxInput("confirmApply", "I reviewed the preview and confirm apply", FALSE),
        shiny::actionButton("applyChange", "Apply approved change"),
        shiny::hr(),
        shiny::h3("Local spending analytics"),
        shiny::uiOutput("analyticsControls")
      ),
      shiny::mainPanel(
        shiny::uiOutput("qualityWarnings"),
        shiny::h3("Import classification decisions"),
        shiny::uiOutput("importReviewControls"),
        shiny::h3("Classification review"),
        shiny::tableOutput("classificationReview"),
        shiny::h3("Reviewed change preview"),
        shiny::verbatimTextOutput("changePreview"),
        shiny::textOutput("applyResult"),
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
        shiny::tableOutput("ledgerTable")
      )
    )
  )

  server <- function(input, output, session) {
    typed_workbook <- function() resolve_repo_path(input$workbook, repo_root)
    typed_statement <- function() resolve_repo_path(input$statement, repo_root)
    snapshot <- shiny::reactiveVal(NULL)
    stagedPreview <- shiny::reactiveVal(NULL)
    applyStatus <- shiny::reactiveVal("")
    foodShareReport <- shiny::reactiveVal(NULL)
    clusterReport <- shiny::reactiveVal(NULL)
    clusterMemberRows <- shiny::reactiveVal(NULL)
    analyticsStatus <- shiny::reactiveVal("Mapping required: choose a period, a Purpose subtree, and four distinct Flow meanings.")
    reset_apply_confirmation <- function() {
      shiny::updateCheckboxInput(session, "confirmApply", value = FALSE)
    }

    load_snapshot <- function() {
      path <- typed_workbook()
      if (!nzchar(path) || !file.exists(path)) {
        stagedPreview(NULL)
        foodShareReport(NULL)
        clusterReport(NULL)
        clusterMemberRows(NULL)
        analyticsStatus("Mapping required: choose a period, a Purpose subtree, and four distinct Flow meanings.")
        reset_apply_confirmation()
        snapshot(list(transactions = list(), issues = list(
          list(code = "missing_workbook", severity = "error", message = "Select an existing local workbook")
        )))
        return(invisible(NULL))
      }
      current <- read_finance_snapshot(path, python_path = python_path, repo_root = repo_root)
      staged <- stagedPreview()
      if (!is.null(staged)) {
        still_current <- if (identical(staged$review_kind, "import")) {
          staged_review_is_current(staged, current$fingerprint, current$taxonomy_fingerprint,
            statement_file_fingerprint(typed_statement()))
        } else identical(as.character(staged$source_fingerprint %||% ""), as.character(current$fingerprint %||% ""))
        if (!still_current) {
          stagedPreview(NULL)
          reset_apply_confirmation()
          applyStatus("Staged decisions were cleared because the workbook, taxonomy, or selected statement changed")
        }
      }
      snapshot(current)
      foodShareReport(NULL)
      clusterReport(NULL)
      clusterMemberRows(NULL)
      analyticsStatus("Mapping required: choose a period, a Purpose subtree, and four distinct Flow meanings.")
    }

    shiny::observeEvent(input$refresh, load_snapshot(), ignoreNULL = FALSE)

    shiny::observeEvent(input$stageImport, {
      workbook <- typed_workbook()
      statement <- typed_statement()
      statement_hash <- statement_file_fingerprint(statement)
      preview <- stage_statement_import(statement, workbook,
        preview_bridge = function(statement_path, workbook_path) {
          python_stage_statement_import(statement_path, workbook_path, python_path, repo_root)
        })
      if (isTRUE(preview$preview_ready)) {
        fresh_snapshot <- read_finance_snapshot(workbook, python_path = python_path, repo_root = repo_root)
        if (!identical(as.character(preview$source_fingerprint %||% ""), as.character(fresh_snapshot$fingerprint %||% ""))) {
          preview$preview_ready <- FALSE
          preview$issues <- c(preview$issues %||% list(), list(list(code = "stale_preview", severity = "error",
            message = "Workbook changed while the import preview was being staged; create a fresh preview")))
        } else {
          choices <- classification_review_choices(fresh_snapshot)
          preview$review_kind <- "import"
          preview$python_base_preview <- preview$python_preview
          preview$classification_choices <- choices
          preview$active_purpose_leaf_ids <- unname(choices$purpose)
          preview$source_file_fingerprint <- statement_hash
        }
      }
      if (should_replace_staged(preview)) {
        stagedPreview(preview)
        reset_apply_confirmation()
        applyStatus("")
      } else {
        applyStatus(paste(c("Preview not staged; previously staged work is kept.", preview_error_lines(preview)),
          collapse = " | "))
      }
    })

    shiny::observeEvent(input$stageImportDecisions, {
      preview <- stagedPreview()
      if (is.null(preview) || !identical(preview$review_kind, "import") || !isTRUE(preview$preview_ready)) {
        applyStatus("Stage a valid statement preview before reviewing import classifications")
        return(invisible(NULL))
      }
      workbook <- typed_workbook()
      fresh_snapshot <- read_finance_snapshot(workbook, python_path = python_path, repo_root = repo_root)
      if (!staged_review_is_current(preview, fresh_snapshot$fingerprint,
          fresh_snapshot$taxonomy_fingerprint, statement_file_fingerprint(typed_statement()))) {
        stagedPreview(NULL)
        applyStatus("Staged decisions were cleared because the workbook, taxonomy, or selected statement changed; preview it again")
        return(invisible(NULL))
      }

      decisions <- lapply(seq_along(preview$row_proposals %||% list()), function(index) {
        proposal <- preview$row_proposals[[index]]
        duplicate <- Filter(function(candidate) identical(as.integer(candidate$proposal_index %||% -1L), index - 1L),
          preview$duplicate_candidates %||% list())
        classification_import_decision(
          transaction_id = proposal$after[["Transaction ID"]] %||% "",
          proposal_index = index,
          flow_id = input[[paste0("import_flow_", index)]],
          purpose_leaf_id = input[[paste0("import_purpose_", index)]],
          tag_ids = input[[paste0("import_tags_", index)]],
          merchant_id = input[[paste0("import_merchant_", index)]],
          owner_approved = isTRUE(input[[paste0("import_approve_", index)]]),
          duplicate_decision = if (length(duplicate)) input[[paste0("import_duplicate_", index)]] else NULL
        )
      })
      resolved <- python_resolve_import_decisions(preview, decisions, python_path, repo_root)
      resolved$active_purpose_leaf_ids <- preview$active_purpose_leaf_ids
      resolved$classification_choices <- preview$classification_choices
      resolved$review_kind <- "import"
      resolved$source_file_fingerprint <- preview$source_file_fingerprint
      stagedPreview(resolved)
      reset_apply_confirmation()
      applyStatus(if (classification_review_complete(resolved)) {
        "All import rows are resolved. Review the full preview, then confirm Apply."
      } else {
        "Decisions staged in Python; resolve each duplicate and approve an active Purpose for every imported row before Apply."
      })
    })

    shiny::observeEvent(input$stageEdit, {
      workbook <- typed_workbook()
      changes <- list()
      if (nzchar(trimws(input$editDescription))) changes$Description <- trimws(input$editDescription)
      if (nzchar(trimws(input$editCategory))) changes$Category <- trimws(input$editCategory)
      if (!is.na(input$editIncome)) changes$Income <- input$editIncome
      if (!is.na(input$editExpenses)) changes$Expenses <- input$editExpenses
      if (!length(changes)) {
        applyStatus("No editable fields were provided")
        return(invisible(NULL))
      }
      target <- edit_target(input$editSheet, input$editRow)
      if (is.null(target)) {
        applyStatus("Choose a source sheet and a row number of 1 or more before staging an edit")
        return(invisible(NULL))
      }
      preview <- stage_ledger_edits(workbook, list(list(
        source_sheet = target$source_sheet,
        source_row = target$source_row,
        changes = changes
      )), preview_bridge = function(workbook_path, edits) {
        python_preview_edits(workbook_path, edits, python_path, repo_root)
      })
      if (should_replace_staged(preview)) {
        stagedPreview(preview)
        reset_apply_confirmation()
        applyStatus("")
      } else {
        applyStatus(paste(c("Edit not staged; previously staged work is kept.", preview_error_lines(preview)),
          collapse = " | "))
      }
    })

    shiny::observeEvent(input$applyChange, {
      preview <- stagedPreview()
      if (is.null(preview)) {
        applyStatus("Stage a preview before apply")
        return(invisible(NULL))
      }
      if (identical(preview$review_kind, "import")) {
        fresh_snapshot <- read_finance_snapshot(typed_workbook(), python_path = python_path, repo_root = repo_root)
        if (!staged_review_is_current(preview, fresh_snapshot$fingerprint,
            fresh_snapshot$taxonomy_fingerprint, statement_file_fingerprint(typed_statement()))) {
          stagedPreview(NULL)
          reset_apply_confirmation()
          applyStatus("Apply blocked: source or taxonomy changed; all staged decisions were cleared")
          return(invisible(NULL))
        }
        if (!classification_review_complete(preview)) {
          applyStatus("Apply blocked: each imported row needs an explicit active, owner-approved Purpose and each duplicate needs an import/skip decision")
          return(invisible(NULL))
        }
      }
      guard_preview <- apply_guard_view(preview)
      result <- apply_reviewed_change(typed_workbook(), guard_preview,
        isTRUE(input$confirmApply),
        apply_bridge = function(workbook_path, reviewed_preview, confirmed) {
          python_apply_preview(workbook_path, reviewed_preview, confirmed, python_path, repo_root)
        })
      applyStatus(result$message)
      if (isTRUE(result$success)) {
        stagedPreview(NULL)
        reset_apply_confirmation()
        load_snapshot()
      }
    })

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
      current <- snapshot()
      sheets <- sort(unique(vapply(current$transactions %||% list(),
        function(transaction) as.character(transaction$source_sheet %||% ""), character(1))))
      sheets <- sheets[nzchar(sheets)]
      shiny::updateSelectInput(session, "editSheet", choices = sheets,
        selected = if (length(sheets)) sheets[[1]] else character(0))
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

    output$importReviewControls <- shiny::renderUI({
      preview <- stagedPreview()
      if (is.null(preview) || !identical(preview$review_kind, "import")) {
        return(shiny::p("Preview a statement to review row-level classifications and duplicate decisions."))
      }
      proposals <- preview$row_proposals %||% list()
      if (!length(proposals)) return(shiny::p("This preview has no proposed transaction rows."))
      choices <- preview$classification_choices %||% list(purpose = character(), flow = character(), tag = character(), merchant = character())
      shiny::tagList(lapply(seq_along(proposals), function(index) {
        proposal <- proposals[[index]]
        decision <- proposal$classification
        # Prefill from the staged owner decision, else from the pending suggestion.
        assignment <- decision %||% proposal$suggestion %||% list()
        after <- proposal$after %||% list()
        duplicate <- Filter(function(candidate) identical(as.integer(candidate$proposal_index %||% -1L), index - 1L),
          preview$duplicate_candidates %||% list())
        purpose_id <- as.character(assignment$purpose_leaf_id %||% "")
        purpose_initial <- if (purpose_id %in% unname(choices$purpose)) purpose_id else ""
        flow_id <- as.character(assignment$flow_id %||% "")
        flow_initial <- if (flow_id %in% unname(choices$flow)) flow_id else ""
        tag_initial <- intersect(as.character(unlist(assignment$tag_ids %||% character(), use.names = FALSE)), unname(choices$tag))
        merchant_id <- as.character(assignment$merchant_id %||% "")
        merchant_initial <- if (merchant_id %in% unname(choices$merchant)) merchant_id else ""
        approve_initial <- !is.null(decision) && identical(decision$review_status %||% "pending", "owner-approved") && nzchar(purpose_initial)
        description <- as.character(after$Description %||% "Unlabeled transaction")
        proposal_id <- as.character(after[["Transaction ID"]] %||% "")
        proposal_date <- as.character(after$Date %||% "")
        class_evidence <- Filter(nzchar, c(
          if (nzchar(as.character(assignment$assignment_method %||% ""))) paste0("Method: ", assignment$assignment_method) else "",
          if (!is.null(assignment$confidence) && !is.na(assignment$confidence)) paste0("Confidence: ", assignment$confidence) else "",
          if (nzchar(as.character(assignment$rationale %||% ""))) paste0("Classification evidence: ", assignment$rationale) else "",
          if (is.null(decision) && nzchar(as.character(proposal$abstention_reason %||% ""))) paste0("No suggestion: ", proposal$abstention_reason) else ""
        ))
        duplicate_controls <- if (length(duplicate)) {
          duplicate_choice <- as.character(duplicate[[1]]$decision %||% "")
          shiny::selectInput(paste0("import_duplicate_", index), "Duplicate decision",
            choices = c("Choose import or skip" = "", "Import" = "import", "Skip" = "skip"), selected = duplicate_choice)
        } else NULL
        shiny::wellPanel(
          shiny::strong(paste0("Row ", index, " — ", proposal$destination_sheet %||% "")),
          shiny::p(paste(Filter(nzchar, c(if (nzchar(proposal_date)) proposal_date else "",
            if (nzchar(proposal_id)) paste0("Transaction ID: ", proposal_id) else "")), collapse = " | ")),
          shiny::p(description),
          shiny::p(as.character(proposal$category_rationale %||% "Review the suggested classification")),
          if (length(class_evidence)) shiny::p(paste(class_evidence, collapse = " | ")) else NULL,
          if (length(duplicate) && nzchar(as.character(duplicate[[1]]$evidence %||% "")))
            shiny::p(paste0("Duplicate evidence: ", duplicate[[1]]$evidence)) else NULL,
          shiny::selectInput(paste0("import_purpose_", index), "Purpose leaf (required)",
            choices = c("Choose a Purpose" = "", choices$purpose), selected = purpose_initial),
          shiny::selectInput(paste0("import_flow_", index), "Flow (optional)",
            choices = c("Unassigned" = "", choices$flow), selected = flow_initial),
          shiny::checkboxGroupInput(paste0("import_tags_", index), "Tags (optional)",
            choices = choices$tag, selected = tag_initial),
          shiny::selectInput(paste0("import_merchant_", index), "Merchant (optional)",
            choices = c("Unassigned" = "", choices$merchant), selected = merchant_initial),
          shiny::checkboxInput(paste0("import_approve_", index), "I approve this Purpose and selected labels", value = approve_initial),
          duplicate_controls
        )
      }))
    })

    output$classificationReview <- shiny::renderTable({
      current <- snapshot()
      if (is.null(current)) return(data.frame())
      rows <- classification_review_rows(current)
      if (!nrow(rows)) return(data.frame())
      rows$tags <- vapply(rows$tags, function(values) paste(values, collapse = ", "), character(1))
      rows[c("transaction_id", "source_sheet", "source_row", "purpose_path", "flow", "suggested_merchant", "tags", "assignment_method", "review_status", "pending", "exception_reason")]
    }, bordered = TRUE, striped = TRUE)

    output$changePreview <- shiny::renderText({
      preview <- stagedPreview()
      if (is.null(preview)) return("No staged preview")
      diff <- render_change_diff(preview)
      issue_lines <- preview_error_lines(preview)
      diff_text <- if (!length(diff)) "Preview contains no proposed rows" else paste(vapply(diff, function(change) {
        paste0(change$destination_sheet, " | Before: ", paste(names(change$before), change$before, sep = "=", collapse = ", "),
          " | After: ", paste(names(change$after), change$after, sep = "=", collapse = ", "),
          " | ", change$category_rationale,
          if (identical(preview$review_kind, "import")) paste0(" | Purpose: ", change$purpose,
            " | Flow: ", change$flow, " | Tags: ", paste(change$tags, collapse = ", "),
            " | Merchant: ", change$merchant, " | Review: ", change$review_status) else "",
          if (change$duplicate_candidate) paste0(" | Duplicate ", change$duplicate_decision,
            if (nzchar(change$duplicate_evidence)) paste0(" (", change$duplicate_evidence, ")") else "") else "")
      }, character(1)), collapse = "\n")
      paste(c(issue_lines, diff_text), collapse = "\n")
    })

    output$applyResult <- shiny::renderText({ applyStatus() })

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
