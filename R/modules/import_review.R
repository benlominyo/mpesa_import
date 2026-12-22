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
  choices <- preview$classification_choices %||% list()
  choice_label <- function(dimension, id) {
    id <- as.character(id %||% "")
    if (!nzchar(id)) return("Unassigned")
    available <- choices[[dimension]] %||% character()
    selected <- match(id, unname(available))
    if (!is.na(selected)) names(available)[[selected]] else id
  }
  lapply(seq_along(proposals), function(index) {
    proposal <- proposals[[index]]
    assignment <- proposal$classification %||% list()
    duplicate <- Filter(function(candidate) identical(as.integer(candidate$proposal_index %||% -1L), index - 1L),
      preview$duplicate_candidates %||% list())
    list(
      destination_sheet = proposal$destination_sheet %||% "",
      before = proposal$before %||% list(),
      after = proposal$after %||% list(),
      category_rationale = proposal$category_rationale %||% "Manual review required",
      duplicate_candidate = isTRUE(proposal$duplicate_candidate),
      purpose = choice_label("purpose", assignment$purpose_leaf_id),
      flow = choice_label("flow", assignment$flow_id),
      tags = unname(vapply(as.character(unlist(assignment$tag_ids %||% character(), use.names = FALSE)),
        function(id) choice_label("tag", id), character(1))),
      merchant = choice_label("merchant", assignment$merchant_id),
      review_status = as.character(assignment$review_status %||% "pending"),
      duplicate_decision = if (length(duplicate)) as.character(duplicate[[1]]$decision %||% "unresolved") else "",
      duplicate_evidence = if (length(duplicate)) as.character(duplicate[[1]]$evidence %||% "") else ""
    )
  })
}

python_stage_statement_import <- function(statement_path, workbook_path, python_path = NULL, repo_root = NULL) {
  if (!requireNamespace("reticulate", quietly = TRUE)) stop("reticulate is required")
  if (is.null(repo_root)) stop("The finance repository root is required to initialize Python", call. = FALSE)
  finance_initialize_python(repo_root, python_path)
  workflow <- reticulate::import("finance_workflow")
  preview <- workflow$preview_import(statement_path, workbook_path)
  proposal_values <- reticulate::py_to_r(preview$row_proposals)
  duplicate_values <- reticulate::py_to_r(preview$duplicate_candidates)
  issue_values <- reticulate::py_to_r(preview$issues)
  list(preview_ready = TRUE,
    python_preview = preview,
    source_fingerprint = as.character(preview$source_fingerprint),
    taxonomy_fingerprint = as.character(preview$taxonomy_fingerprint),
    row_proposals = lapply(proposal_values, python_row_proposal_to_r),
    duplicate_candidates = lapply(duplicate_values, python_duplicate_candidate_to_r),
    issues = lapply(issue_values, python_issue_to_r))
}

python_field <- function(value, name, default = NULL) {
  tryCatch(value[[name]], error = function(error) default)
}

python_plain <- function(value) {
  if (is.null(value)) return(NULL)
  tryCatch(reticulate::py_to_r(value), error = function(error) value)
}

python_issue_to_r <- function(issue) {
  list(code = as.character(python_plain(python_field(issue, "code", "issue")) %||% "issue"),
    message = as.character(python_plain(python_field(issue, "message", "")) %||% ""),
    severity = as.character(python_plain(python_field(issue, "severity", "error")) %||% "error"),
    sheet = python_plain(python_field(issue, "sheet")), coordinate = python_plain(python_field(issue, "coordinate")))
}

python_assignment_to_r <- function(assignment) {
  assignment <- python_plain(assignment)
  if (is.null(assignment)) return(NULL)
  list(
    transaction_id = python_plain(python_field(assignment, "transaction_id")),
    flow_id = python_plain(python_field(assignment, "flow_id")),
    purpose_leaf_id = python_plain(python_field(assignment, "purpose_leaf_id")),
    tag_ids = as.character(unlist(python_plain(python_field(assignment, "tag_ids", list())) %||% list(), use.names = FALSE)),
    merchant_id = python_plain(python_field(assignment, "merchant_id")),
    assignment_method = as.character(python_plain(python_field(assignment, "assignment_method", "")) %||% ""),
    confidence = suppressWarnings(as.numeric(python_plain(python_field(assignment, "confidence")) %||% NA_real_)),
    rationale = as.character(python_plain(python_field(assignment, "rationale", "")) %||% ""),
    review_status = as.character(python_plain(python_field(assignment, "review_status", "pending")) %||% "pending")
  )
}

python_row_proposal_to_r <- function(proposal) {
  list(
    destination_sheet = as.character(python_plain(python_field(proposal, "destination_sheet", "")) %||% ""),
    destination_row = suppressWarnings(as.integer(python_plain(python_field(proposal, "destination_row", 0L)) %||% 0L)),
    before = python_plain(python_field(proposal, "before", list())) %||% list(),
    after = python_plain(python_field(proposal, "after", list())) %||% list(),
    category_rationale = as.character(python_plain(python_field(proposal, "category_rationale", "")) %||% ""),
    duplicate_candidate = isTRUE(python_plain(python_field(proposal, "duplicate_candidate", FALSE))),
    approved = python_plain(python_field(proposal, "approved")),
    classification = python_assignment_to_r(python_field(proposal, "classification")),
    # A pending rule/model hint; never the owner decision held in classification.
    suggestion = python_assignment_to_r(python_field(proposal, "suggestion")),
    abstention_reason = python_plain(python_field(proposal, "abstention_reason"))
  )
}

python_duplicate_candidate_to_r <- function(candidate) {
  list(receipt_number = python_plain(python_field(candidate, "receipt_number")),
    evidence = as.character(python_plain(python_field(candidate, "evidence", "")) %||% ""),
    proposal_index = suppressWarnings(as.integer(python_plain(python_field(candidate, "proposal_index", NA_integer_)) %||% NA_integer_)),
    decision = python_plain(python_field(candidate, "decision")))
}

resolve_import_decisions_with <- function(preview, decisions, decision_factory, resolver) {
  stopifnot(is.list(decisions), is.function(decision_factory), is.function(resolver))
  python_decisions <- lapply(decisions, function(decision) {
    index <- suppressWarnings(as.integer(decision$proposal_index %||% NA_integer_))
    if (!is.na(index)) {
      if (index < 1L) stop("R import proposal indexes must be one-based positive integers", call. = FALSE)
      index <- index - 1L
    } else index <- NULL
    tags <- as.character(unlist(decision$tag_ids %||% character(), use.names = FALSE))
    do.call(decision_factory, list(
      transaction_id = decision$transaction_id %||% NULL,
      proposal_index = index,
      flow_id = decision$flow_id %||% NULL,
      purpose_leaf_id = decision$purpose_leaf_id %||% NULL,
      tag_ids = as.list(tags),
      merchant_id = decision$merchant_id %||% NULL,
      owner_approved = isTRUE(decision$owner_approved),
      duplicate_decision = decision$duplicate_decision %||% NULL
    ))
  })
  resolver(preview, python_decisions)
}

python_resolve_import_decisions <- function(preview, decisions, python_path = NULL, repo_root = NULL) {
  if (!requireNamespace("reticulate", quietly = TRUE)) stop("reticulate is required")
  if (is.null(repo_root)) stop("The finance repository root is required to initialize Python", call. = FALSE)
  python_base_preview <- preview$python_base_preview
  if (is.null(python_base_preview)) python_base_preview <- preview$python_preview
  if (is.null(python_base_preview)) stop("No staged Python import preview is available", call. = FALSE)
  finance_initialize_python(repo_root, python_path)
  workflow <- reticulate::import("finance_workflow")
  decision_factory <- function(...) workflow$ImportDecision(...)
  resolver <- function(python_preview, python_decisions) workflow$resolve_import_decisions(python_preview, python_decisions)
  resolved <- resolve_import_decisions_with(python_base_preview, decisions,
    decision_factory, resolver)
  preview$python_base_preview <- python_base_preview
  preview$python_preview <- resolved
  preview$row_proposals <- lapply(reticulate::py_to_r(resolved$row_proposals), python_row_proposal_to_r)
  preview$duplicate_candidates <- lapply(reticulate::py_to_r(resolved$duplicate_candidates), python_duplicate_candidate_to_r)
  preview$source_fingerprint <- as.character(resolved$source_fingerprint)
  preview$taxonomy_fingerprint <- as.character(resolved$taxonomy_fingerprint)
  preview
}

statement_file_fingerprint <- function(statement_path) {
  if (is.null(statement_path) || length(statement_path) != 1L || !file.exists(statement_path)) return("")
  unname(as.character(tools::md5sum(statement_path)))
}

staged_review_is_current <- function(preview, source_fingerprint, taxonomy_fingerprint, source_file_fingerprint = "") {
  if (is.null(preview) || !is.list(preview)) return(FALSE)
  same <- function(left, right) {
    length(left) == 1L && length(right) == 1L && !is.na(left) && !is.na(right) && identical(as.character(left), as.character(right))
  }
  same(preview$source_fingerprint, source_fingerprint) &&
    same(preview$taxonomy_fingerprint, taxonomy_fingerprint) &&
    same(preview$source_file_fingerprint %||% "", source_file_fingerprint %||% "")
}

apply_guard_view <- function(preview) {
  if (!identical(preview$review_kind, "import") || !classification_review_complete(preview)) return(preview)
  guarded <- preview
  # Python receives the untouched preview and revalidates every blocking condition.
  # Remove only the R-side duplicate-review marker that the resolved Python preview now satisfies.
  guarded$issues <- Filter(function(issue) !identical(as.character(issue$code %||% ""), "duplicate_review_required"),
    preview$issues %||% list())
  guarded
}
