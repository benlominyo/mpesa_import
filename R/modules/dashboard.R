dashboard_food_share_summary <- function(report) {
  stopifnot(is.list(report))
  list(
    period = as.character(report$period %||% ""),
    gross_purchase_amount = suppressWarnings(as.numeric(report$gross_purchase_amount %||% 0)),
    gross_purchase_count = suppressWarnings(as.integer(report$gross_purchase_count %||% 0)),
    food_numerator_amount = suppressWarnings(as.numeric(report$food_numerator_amount %||% 0)),
    food_numerator_count = suppressWarnings(as.integer(report$food_numerator_count %||% 0)),
    gross_amount_share = suppressWarnings(as.numeric(report$gross_amount_share %||% NA_real_)),
    gross_count_share = suppressWarnings(as.numeric(report$gross_count_share %||% NA_real_)),
    purpose_coverage_amount = suppressWarnings(as.numeric(report$purpose_coverage_amount %||% 0)),
    purpose_coverage_count = suppressWarnings(as.numeric(report$purpose_coverage_count %||% 0)),
    excluded_income_amount = suppressWarnings(as.numeric(report$excluded_income_amount %||% 0)),
    excluded_transfer_amount = suppressWarnings(as.numeric(report$excluded_transfer_amount %||% 0)),
    excluded_refund_amount = suppressWarnings(as.numeric(report$excluded_refund_amount %||% 0)),
    suppressed_reason = as.character(report$suppressed_reason %||% "")
  )
}

dashboard_cluster_summary <- function(report) {
  stopifnot(is.list(report))
  list(
    period = as.character(report$period %||% ""),
    chosen_cluster_count = suppressWarnings(as.integer(report$chosen_cluster_count %||% 0)),
    random_state = suppressWarnings(as.integer(report$random_state %||% 42L)),
    feature_mode = as.character(report$feature_mode %||% "text_merchant"),
    provisional = isTRUE(report$provisional),
    status = "Provisional exploration only",
    suppressed_reason = as.character(report$suppressed_reason %||% ""),
    aggregate_member_counts = vapply(report$aggregate_descriptors %||% list(), function(item) {
      suppressWarnings(as.integer(item$member_count %||% 0))
    }, integer(1))
  )
}

dashboard_totals <- function(snapshot) {
  rows <- normalize_ledger_rows(snapshot)
  income <- sum(rows$income, na.rm = TRUE)
  expenses <- sum(rows$expenses, na.rm = TRUE)
  list(income = income, expenses = expenses, net = income - expenses)
}

dashboard_quality_warnings <- function(snapshot) {
  issues <- snapshot$issues %||% list()
  Filter(function(issue) {
    severity <- issue$severity %||% "warning"
    identical(severity, "warning") || identical(severity, "error")
  }, issues)
}

read_finance_snapshot <- function(workbook_path, python_path = NULL, repo_root = NULL) {
  if (!requireNamespace("reticulate", quietly = TRUE)) {
    stop("The reticulate R package is required")
  }
  if (is.null(repo_root)) {
    stop("The finance repository root is required to initialize Python", call. = FALSE)
  }
  finance_initialize_python(repo_root, python_path)
  workflow <- reticulate::import("finance_workflow")
  snapshot <- workflow$read_snapshot(reticulate::r_to_py(normalizePath(workbook_path, mustWork = TRUE)))

  transactions <- lapply(reticulate::py_to_r(snapshot$transactions), function(transaction) {
    list(
      transaction_id = if (is.null(transaction$transaction_id)) "" else as.character(transaction$transaction_id),
      source_sheet = transaction$source_sheet,
      source_row = transaction$source_row,
      date = as.character(transaction$date %||% ""),
      description = transaction$description,
      category = transaction$category,
      income = transaction$income,
      expenses = transaction$expenses,
      balance = transaction$balance
    )
  })
  issues <- lapply(reticulate::py_to_r(snapshot$issues), function(issue) {
    list(code = issue$code, message = issue$message, severity = issue$severity,
      sheet = issue$sheet, coordinate = issue$coordinate)
  })
  taxonomy_nodes <- lapply(reticulate::py_to_r(snapshot$taxonomy_nodes), function(node) list(
    label_id = as.character(node$label_id), dimension = as.character(node$dimension),
    display_name = as.character(node$display_name), parent_id = if (is.null(node$parent_id)) NULL else as.character(node$parent_id), active = isTRUE(node$active)))
  merchants <- lapply(reticulate::py_to_r(snapshot$merchants), function(merchant) list(
    merchant_id = as.character(merchant$merchant_id), display_name = as.character(merchant$display_name), active = isTRUE(merchant$active)))
  merchant_aliases <- lapply(reticulate::py_to_r(snapshot$merchant_aliases), function(alias) list(
    alias_id = as.character(alias$alias_id), merchant_id = as.character(alias$merchant_id),
    normalized_pattern = as.character(alias$normalized_pattern), match_type = as.character(alias$match_type), active = isTRUE(alias$active)))
  transaction_labels <- lapply(reticulate::py_to_r(snapshot$transaction_labels), function(label) list(
    transaction_id = as.character(label$transaction_id), dimension = as.character(label$dimension),
    label_id = as.character(label$label_id), assignment_method = as.character(label$assignment_method), review_status = as.character(label$review_status)))
  taxonomy_module <- reticulate::import("finance_workflow.taxonomy")
  taxonomy_version <- as.character(taxonomy_module$taxonomy_fingerprint(snapshot$taxonomy_nodes, snapshot$merchant_aliases))

  list(transactions = transactions, taxonomy_nodes = taxonomy_nodes, merchants = merchants,
    merchant_aliases = merchant_aliases, transaction_labels = transaction_labels, issues = issues,
    fingerprint = snapshot$fingerprint_sha256,
    taxonomy_fingerprint = taxonomy_version,
    category_choices = reticulate::py_to_r(snapshot$category_choices))
}
