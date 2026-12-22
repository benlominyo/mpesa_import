source("../../modules/dashboard.R")
source("../../modules/classification.R")
source("../../modules/transactions.R")

test_that("dashboard reports quality warnings for malformed ledger rows", {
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


test_that("cluster summary carries aggregate diagnostics without exposing row details", {
  report <- list(period = "2026-05", chosen_cluster_count = 2, random_state = 42,
    feature_mode = "spending_pattern", provisional = TRUE, quality = 10.5,
    stability = NULL, suppressed_reason = "", aggregate_descriptors = list(
      list(provisional_cluster_id = "provisional-0", member_count = 3,
        aggregate_mean = 25, transaction_id = "private-tx", description = "private")))

  summary <- dashboard_cluster_summary(report)
  display <- dashboard_cluster_summary_text(summary)

  expect_equal(summary$quality, 10.5)
  expect_equal(summary$aggregate_descriptors[[1]]$member_count, 3L)
  expect_match(display, "Provisional exploration only")
  expect_match(display, "spending_pattern")
  expect_false(any(grepl("private-tx|private|source_row", paste(unlist(summary), collapse = " "))))
})


test_that("analytics request validation requires explicit semantic mappings", {
  snapshot <- list(transactions = list(list(period = "2026-06")), taxonomy_nodes = list(
    list(label_id = "purpose_food", dimension = "purpose", display_name = "Food", parent_id = NULL, active = TRUE),
    list(label_id = "flow_1", dimension = "flow", display_name = "One", parent_id = NULL, active = TRUE),
    list(label_id = "flow_2", dimension = "flow", display_name = "Two", parent_id = NULL, active = TRUE),
    list(label_id = "flow_3", dimension = "flow", display_name = "Three", parent_id = NULL, active = TRUE),
    list(label_id = "flow_4", dimension = "flow", display_name = "Four", parent_id = NULL, active = TRUE)
  ))
  flows <- list(expense = "flow_1", income = "flow_2", transfer = "flow_3", refund = "flow_4")

  missing <- analytics_request_validation(snapshot, "2026-06", "purpose_food", flows[1:2], 2, "text_merchant")
  valid <- analytics_request_validation(snapshot, "2026-06", "purpose_food", flows, 2, "text_merchant")

  expect_false(missing$valid)
  expect_match(missing$reason, "Flow")
  expect_true(valid$valid)
  expect_equal(valid$period, "2026-06")
  expect_equal(valid$food_purpose_ids, "purpose_food")
  expect_identical(valid$flow_mapping, flows)
  expect_equal(valid$n_clusters, 2L)
  expect_equal(valid$feature_mode, "text_merchant")
})

test_that("month key separates years and sorts by period", {
  expect_false(month_key(as.Date("2025-01-05")) == month_key(as.Date("2026-01-05")))
  expect_equal(month_key(as.Date("2026-01-05")), "2026-01")
  expect_equal(month_key("2026-02-03"), "2026-02")
  expect_equal(month_key("not a date"), "")
})

test_that("ledger rows key months by year and month, not month name", {
  snapshot <- list(transactions = list(
    list(source_sheet = "January", source_row = 5, date = "2025-01-05", description = "a",
      category = "Food", income = NA, expenses = 1),
    list(source_sheet = "January", source_row = 6, date = "2026-01-05", description = "b",
      category = "Food", income = NA, expenses = 2)
  ))
  expect_equal(normalize_ledger_rows(snapshot)$month, c("2025-01", "2026-01"))
})

test_that("nested flows are not offered for analytics", {
  snapshot <- list(taxonomy_nodes = list(
    list(label_id = "flow_expense", dimension = "flow", display_name = "Expense", parent_id = NULL, active = TRUE),
    list(label_id = "flow_child", dimension = "flow", display_name = "Child", parent_id = "flow_expense", active = TRUE)
  ))
  ids <- unname(analytics_active_flow_choices(snapshot))
  expect_true("flow_expense" %in% ids)
  expect_false("flow_child" %in% ids)
})

test_that("blank purpose segment renders the same in both modules", {
  nodes <- classification_nodes_by_id(list(
    list(label_id = "purpose_root", dimension = "purpose", display_name = "Household", parent_id = NULL, active = TRUE),
    list(label_id = "purpose_blank", dimension = "purpose", display_name = "", parent_id = "purpose_root", active = TRUE)
  ))
  expect_equal(classification_node_path("purpose_blank", nodes), "")
  expect_equal(.analytics_purpose_path(nodes[["purpose_blank"]], nodes), "")
})

test_that("text-dated rows take their month from the snapshot period", {
  snapshot <- list(transactions = list(list(source_sheet = "2026-01", source_row = 2, date = "01/05/26",
    period = "2026-01", description = "a", category = NULL, income = 10, expenses = NULL)))
  expect_equal(normalize_ledger_rows(snapshot)$month, "2026-01")
})

test_that("month falls back to date when period missing", {
  snapshot <- list(transactions = list(list(source_sheet = "January", source_row = 5, date = "2026-01-05",
    description = "a", category = NULL, income = 10, expenses = NULL)))
  expect_equal(normalize_ledger_rows(snapshot)$month, "2026-01")
})
