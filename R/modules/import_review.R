stage_statement_import <- function(statement_path, workbook_path, preview_bridge = NULL) {
  stopifnot(is.character(statement_path), length(statement_path) == 1)
  stopifnot(is.character(workbook_path), length(workbook_path) == 1)

  if (!file.exists(statement_path)) {
    return(list(preview_ready = FALSE, issues = list(list(
      code = "missing_statement", severity = "error", message = "Selected statement does not exist"
    )), proposals = list(), duplicate_candidates = list()))
  }
  if (!file.exists(workbook_path)) {
    return(list(preview_ready = FALSE, issues = list(list(
      code = "missing_workbook", severity = "error", message = "Workbook does not exist"
    )), proposals = list(), duplicate_candidates = list()))
  }

  if (!is.null(preview_bridge)) {
    preview <- preview_bridge(statement_path, workbook_path)
  } else {
    preview <- list(preview_ready = TRUE, issues = list(), proposals = list(), duplicate_candidates = list())
  }

  preview
}

render_change_diff <- function(preview) {
  proposals <- preview$row_proposals %||% preview$proposals %||% list()
  lapply(proposals, function(proposal) {
    list(
      destination_sheet = proposal$destination_sheet %||% "",
      before = proposal$before %||% list(),
      after = proposal$after %||% list(),
      category_rationale = proposal$category_rationale %||% "Manual review required",
      duplicate_candidate = isTRUE(proposal$duplicate_candidate)
    )
  })
}

python_stage_statement_import <- function(statement_path, workbook_path, python_path = NULL, repo_root = NULL) {
  if (!requireNamespace("reticulate", quietly = TRUE)) stop("reticulate is required")
  if (is.null(repo_root)) stop("The finance repository root is required to initialize Python", call. = FALSE)
  finance_initialize_python(repo_root, python_path)
  workflow <- reticulate::import("finance_workflow")
  preview <- workflow$preview_import(statement_path, workbook_path)
  list(preview_ready = TRUE,
    python_preview = preview,
    source_fingerprint = preview$source_fingerprint,
    row_proposals = reticulate::py_to_r(preview$row_proposals),
    duplicate_candidates = reticulate::py_to_r(preview$duplicate_candidates),
    issues = lapply(reticulate::py_to_r(preview$issues), function(issue) list(
      code = issue$code, message = issue$message, severity = issue$severity,
      sheet = issue$sheet, coordinate = issue$coordinate)))
}
