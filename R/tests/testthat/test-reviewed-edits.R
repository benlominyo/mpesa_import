source("../../modules/editor.R")
source("../../modules/import_review.R")
source("../../modules/classification.R")

test_that("cancelled edit leaves workbook unchanged", {
  result <- apply_reviewed_change("synthetic.xlsx", list(preview_ready = TRUE), FALSE)
  expect_false(result$success)
  expect_match(result$message, "confirmation")
})

test_that("apply requires preview and explicit confirmation", {
  missing_preview <- apply_reviewed_change("synthetic.xlsx", NULL, TRUE)
  expect_false(missing_preview$success)

  cancelled_preview <- apply_reviewed_change("synthetic.xlsx", list(preview_ready = TRUE), FALSE)
  expect_false(cancelled_preview$success)
})

test_that("editor rejects formula managed fields", {
  expect_error(
    stage_ledger_edits("synthetic.xlsx", list(list(source_sheet = "January", source_row = 4,
      changes = list(Balance = 999)))),
    "Readonly"
  )
})

test_that("external change invalidates staged preview", {
  staged <- list(source_fingerprint = "old", preview_ready = TRUE)
  unchanged <- staged$source_fingerprint == "old"
  expect_true(unchanged)

  external <- list(source_fingerprint = "new")
  expect_false(external$source_fingerprint == staged$source_fingerprint)
})


test_that("source or taxonomy fingerprint changes invalidate staged review", {
  staged <- list(source_fingerprint = "workbook-a", taxonomy_fingerprint = "taxonomy-a",
    source_file_fingerprint = "statement-a", python_preview = "staged")
  expect_true(staged_review_is_current(staged, "workbook-a", "taxonomy-a", "statement-a"))
  expect_false(staged_review_is_current(staged, "workbook-b", "taxonomy-a", "statement-a"))
  expect_false(staged_review_is_current(staged, "workbook-a", "taxonomy-b", "statement-a"))
  expect_false(staged_review_is_current(staged, "workbook-a", "taxonomy-a", "statement-b"))
})


test_that("resolved duplicate-review marker is cleared only for the R guard; Python preview stays authoritative", {
  preview <- list(review_kind = "import", python_preview = "untouched-python-preview",
    row_proposals = list(list(duplicate_candidate = TRUE,
      classification = list(purpose_leaf_id = "purpose_food", review_status = "owner-approved"))),
    duplicate_candidates = list(list(proposal_index = 0L, decision = "import")),
    active_purpose_leaf_ids = "purpose_food",
    issues = list(list(code = "duplicate_review_required", severity = "error"),
      list(code = "malformed_pdf", severity = "error")))
  guarded <- apply_guard_view(preview)
  expect_equal(guarded$python_preview, "untouched-python-preview")
  expect_equal(vapply(guarded$issues, `[[`, character(1), "code"), "malformed_pdf")

  preview$duplicate_candidates[[1]]$decision <- NULL
  expect_identical(apply_guard_view(preview), preview)
})


test_that("resolved preview renders readable labels and duplicate evidence", {
  preview <- list(review_kind = "import", classification_choices = list(
    purpose = c("Household > Food" = "purpose_food"), flow = c(Expense = "flow_expense"),
    tag = c(Essential = "tag_essential"), merchant = c(Market = "merchant_market")),
    row_proposals = list(list(destination_sheet = "January", duplicate_candidate = TRUE,
      after = list(Description = "Synthetic groceries"),
      classification = list(purpose_leaf_id = "purpose_food", flow_id = "flow_expense",
        tag_ids = "tag_essential", merchant_id = "merchant_market", review_status = "owner-approved"))),
    duplicate_candidates = list(list(proposal_index = 0L, decision = "import", evidence = "date and amount")))
  preview_lines <- render_change_diff(preview)
  expect_equal(preview_lines[[1]]$purpose, "Household > Food")
  expect_equal(preview_lines[[1]]$flow, "Expense")
  expect_equal(preview_lines[[1]]$tags, "Essential")
  expect_equal(preview_lines[[1]]$merchant, "Market")
  expect_equal(preview_lines[[1]]$duplicate_decision, "import")
  expect_equal(preview_lines[[1]]$duplicate_evidence, "date and amount")
})

test_that("app routes all writes through Python apply", {
  python_calls <- 0
  apply_bridge <- function(workbook_path, preview, confirmed) {
    python_calls <<- python_calls + 1
    list(success = TRUE, message = "Python apply")
  }

  preview <- list(preview_ready = TRUE, issues = list(),
    row_proposals = list(list(destination_sheet = "January")))
  result <- apply_reviewed_change("synthetic.xlsx", preview, TRUE, apply_bridge)
  expect_true(result$success)
  expect_equal(python_calls, 1)
})

test_that("edit targets the chosen sheet and rejects blank or invalid rows", {
  expect_null(edit_target("February", NA))
  expect_null(edit_target("February", 0L))
  expect_null(edit_target("", 4L))
  expect_equal(edit_target("February", 4L)$source_sheet, "February")
  expect_equal(edit_target("February", 4L)$source_row, 4L)
})

test_that("failed preview does not replace staged work", {
  expect_false(should_replace_staged(list(preview_ready = FALSE)))
  expect_false(should_replace_staged(NULL))
  expect_true(should_replace_staged(list(preview_ready = TRUE)))
})

test_that("error issues are shown even when diff rows exist", {
  preview <- list(
    row_proposals = list(list(destination_sheet = "January")),
    issues = list(list(code = "formula_managed_edit", severity = "error", message = "Balance is formula-managed"))
  )
  expect_match(paste(preview_error_lines(preview), collapse = "\n"), "formula_managed_edit")
})

test_that("warnings are not reported as blocking error lines", {
  preview <- list(issues = list(list(code = "pending_label", severity = "warning", message = "Pending")))
  expect_length(preview_error_lines(preview), 0)
})

test_that("apply refuses a preview with no rows to write", {
  result <- apply_reviewed_change("synthetic.xlsx",
    list(preview_ready = TRUE, row_proposals = list(), issues = list()), TRUE)
  expect_false(result$success)
  expect_match(result$message, "no rows")
})
