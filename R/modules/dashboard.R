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

  list(transactions = transactions, issues = issues,
    fingerprint = snapshot$fingerprint_sha256,
    category_choices = reticulate::py_to_r(snapshot$category_choices))
}
