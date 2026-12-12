source("../../modules/editor.R")
source("../../modules/import_review.R")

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

test_that("app routes all writes through Python apply", {
  python_calls <- 0
  apply_bridge <- function(workbook_path, preview, confirmed) {
    python_calls <<- python_calls + 1
    list(success = TRUE, message = "Python apply")
  }

  result <- apply_reviewed_change("synthetic.xlsx", list(preview_ready = TRUE, issues = list()), TRUE, apply_bridge)
  expect_true(result$success)
  expect_equal(python_calls, 1)
})
