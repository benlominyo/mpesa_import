edit_target <- function(sheet, row) {
  row_number <- suppressWarnings(as.integer(row))
  sheet_name <- as.character(sheet %||% "")
  if (length(row_number) != 1L || is.na(row_number) || row_number < 1L) return(NULL)
  if (length(sheet_name) != 1L || !nzchar(sheet_name)) return(NULL)
  list(source_sheet = sheet_name, source_row = row_number)
}

should_replace_staged <- function(preview) {
  is.list(preview) && isTRUE(preview$preview_ready)
}

preview_error_lines <- function(preview) {
  issues <- preview$issues %||% list()
  errors <- Filter(function(issue) identical(as.character(issue$severity %||% "error"), "error"), issues)
  vapply(errors, function(issue) {
    paste0(issue$code %||% "issue", ": ", issue$message %||% "")
  }, character(1))
}

stage_ledger_edits <- function(workbook_path, edits, preview_bridge = NULL) {
  stopifnot(is.character(workbook_path), length(workbook_path) == 1)
  stopifnot(is.list(edits))

  allowed_fields <- c("Date", "Description", "Category", "Income", "Expenses")
  for (edit in edits) {
    changed_fields <- names(edit$changes %||% list())
    rejected <- setdiff(changed_fields, allowed_fields)
    if (length(rejected)) {
      stop(paste("Readonly or formula-managed fields cannot be staged:", paste(rejected, collapse = ", ")))
    }
  }

  if (!is.null(preview_bridge)) {
    return(preview_bridge(workbook_path, edits))
  }

  list(workbook_path = workbook_path, edits = edits, preview_ready = FALSE,
    preview = NULL, issues = list())
}

apply_reviewed_change <- function(workbook_path, preview, user_confirmed, apply_bridge = NULL) {
  if (is.null(preview) || !is.list(preview)) {
    return(list(success = FALSE, message = "A preview is required"))
  }
  if (!isTRUE(user_confirmed)) {
    return(list(success = FALSE, message = "Explicit confirmation is required"))
  }
  if (!is.null(preview$issues) && length(preview$issues)) {
    blocking <- vapply(preview$issues, function(issue) {
      identical(issue$severity %||% "error", "error")
    }, logical(1))
    if (any(blocking)) {
      return(list(success = FALSE, message = "Blocked preview cannot be applied"))
    }
  }
  if (!length(preview$row_proposals %||% list())) {
    return(list(success = FALSE, message = "Preview has no rows to apply"))
  }
  if (!is.null(apply_bridge)) {
    return(apply_bridge(workbook_path, preview, TRUE))
  }

  list(success = FALSE, message = "Python apply bridge is required")
}

python_preview_edits <- function(workbook_path, edits, python_path = NULL, repo_root = NULL) {
  if (!requireNamespace("reticulate", quietly = TRUE)) stop("reticulate is required")
  if (is.null(repo_root)) stop("The finance repository root is required to initialize Python", call. = FALSE)
  finance_initialize_python(repo_root, python_path)
  workflow <- reticulate::import("finance_workflow")
  ledger_edits <- lapply(edits, function(edit) {
    workflow$LedgerEdit(
      source_sheet = edit$source_sheet,
      source_row = as.integer(edit$source_row),
      changes = edit$changes
    )
  })
  preview <- workflow$preview_edits(workbook_path, ledger_edits)
  list(preview_ready = TRUE,
    python_preview = preview,
    source_fingerprint = preview$source_fingerprint,
    row_proposals = reticulate::py_to_r(preview$row_proposals),
    duplicate_candidates = reticulate::py_to_r(preview$duplicate_candidates),
    issues = lapply(reticulate::py_to_r(preview$issues), function(issue) list(
      code = issue$code, message = issue$message, severity = issue$severity,
      sheet = issue$sheet, coordinate = issue$coordinate)))
}

python_apply_preview <- function(workbook_path, preview, confirmed, python_path = NULL, repo_root = NULL) {
  if (!requireNamespace("reticulate", quietly = TRUE)) stop("reticulate is required")
  if (is.null(repo_root)) stop("The finance repository root is required to initialize Python", call. = FALSE)
  finance_initialize_python(repo_root, python_path)
  workflow <- reticulate::import("finance_workflow")
  python_preview <- preview$python_preview
  if (is.null(python_preview)) stop("No staged Python preview is available")
  result <- workflow$apply_preview(workbook_path, python_preview, confirmed = isTRUE(confirmed))
  result_issues <- lapply(reticulate::py_to_r(result$issues), function(issue) list(
    code = issue$code, message = issue$message, severity = issue$severity,
    sheet = issue$sheet, coordinate = issue$coordinate))
  list(success = isTRUE(result$success), message = result$message,
    issues = result_issues, backup_path = result$backup_path)
}
