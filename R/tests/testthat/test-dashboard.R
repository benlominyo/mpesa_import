source("../../modules/dashboard.R")
source("../../modules/transactions.R")

test_that("dashboard totals use ledger values and report quality warnings", {
  snapshot <- list(
    transactions = list(
      list(source_sheet = "January", source_row = 4, date = "2026-01-05", description = "Salary", category = "Income", income = 1000, expenses = NULL),
      list(source_sheet = "January", source_row = 5, date = "bad-date", description = "Groceries", category = NULL, income = NULL, expenses = 125),
      list(source_sheet = "February", source_row = 4, date = "2026-02-02", description = "Rent", category = "Utilities", income = NULL, expenses = 500)
    ),
    issues = list(
      list(code = "malformed_date", severity = "warning", sheet = "January", coordinate = "A5"),
      list(code = "missing_category", severity = "warning", sheet = "January", coordinate = "D5")
    )
  )

  totals <- dashboard_totals(snapshot)
  expect_equal(totals$income, 1000)
  expect_equal(totals$expenses, 625)
  expect_equal(totals$net, 375)
  expect_equal(length(dashboard_quality_warnings(snapshot)), 2)
})


test_that("dashboard rows retain sheet and row traceability", {
  snapshot <- list(transactions = list(
    list(source_sheet = "January", source_row = 7, date = "2026-01-10", description = "Synthetic", category = "Food", income = NULL, expenses = 42)
  ))

  rows <- normalize_ledger_rows(snapshot)
  expect_equal(rows$source_sheet[[1]], "January")
  expect_equal(rows$source_row[[1]], 7)
})


test_that("refresh policy reloads only on action or file change", {
  expect_true(should_refresh_snapshot(last_mtime = 10, current_mtime = 11))
  expect_false(should_refresh_snapshot(last_mtime = 10, current_mtime = 10))
  expect_true(should_refresh_snapshot(last_mtime = 10, current_mtime = 10, user_action = TRUE))
})
