source("../../modules/dashboard.R")
source("../../modules/python_bridge.R")


test_that("R consumes aggregate analytics only", {
  report <- list(
    period = "2026-01",
    gross_purchase_amount = 150,
    gross_purchase_count = 2,
    food_numerator_amount = 100,
    food_numerator_count = 1,
    gross_amount_share = 2 / 3,
    gross_count_share = 0.5,
    classified_only_amount_share = 0.8,
    purpose_coverage_amount = 2 / 3,
    purpose_coverage_count = 0.5,
    excluded_income_amount = 1000,
    excluded_transfer_amount = 200,
    excluded_refund_amount = 25,
    suppressed_reason = ""
  )

  summary <- dashboard_food_share_summary(report)
  expect_equal(summary$period, "2026-01")
  expect_equal(summary$suppressed_reason, "")
  expect_equal(summary$classified_only_amount_share, 0.8)
  expect_match(summary$gross_amount_denominator_label, "all included Expense-flow purchase amount")
  expect_match(summary$gross_count_denominator_label, "all included Expense-flow purchase count")
  expect_match(summary$classified_only_denominator_label, "Purpose-classified")
  display <- dashboard_food_share_text(summary)
  expect_match(display, "Included Expense-flow purchases: 2 totaling 150")
  expect_match(display, "Food numerator: 1 purchases totaling 100")
  expect_match(display, "Excluded refunds: 25")
  expect_false(any(grepl("Synthetic|tx-|description|source_row", paste(unlist(summary), collapse = " "))))
})


test_that("R cluster view remains provisional and aggregate-only", {
  cluster <- list(period = "2026-01", chosen_cluster_count = 2, random_state = 17,
    feature_mode = "text_merchant", provisional = TRUE,
    suppressed_reason = "insufficient eligible period rows", aggregate_descriptors = list())
  view <- dashboard_cluster_summary(cluster)

  expect_true(view$provisional)
  expect_equal(view$period, "2026-01")
  expect_equal(view$random_state, 17L)
  expect_equal(view$feature_mode, "text_merchant")
  expect_match(view$status, "Provisional")
})


test_that("analytics controls expand active Purpose descendants and require four distinct Flows", {
  snapshot <- list(
    transactions = list(
      list(period = "2026-01"), list(period = "2026-02"), list(period = "")
    ),
    taxonomy_nodes = list(
      list(label_id = "purpose_food", dimension = "purpose", display_name = "Food", parent_id = NULL, active = TRUE),
      list(label_id = "purpose_grocery", dimension = "purpose", display_name = "Groceries", parent_id = "purpose_food", active = TRUE),
      list(label_id = "purpose_inactive", dimension = "purpose", display_name = "Old", parent_id = "purpose_food", active = FALSE),
      list(label_id = "flow_a", dimension = "flow", display_name = "Cash out", parent_id = NULL, active = TRUE),
      list(label_id = "flow_b", dimension = "flow", display_name = "Cash in", parent_id = NULL, active = TRUE),
      list(label_id = "flow_c", dimension = "flow", display_name = "Move", parent_id = NULL, active = TRUE),
      list(label_id = "flow_d", dimension = "flow", display_name = "Return", parent_id = NULL, active = TRUE),
      list(label_id = "flow_old", dimension = "flow", display_name = "Old flow", parent_id = NULL, active = FALSE)
    )
  )

  expect_equal(analytics_period_choices(snapshot), c("2026-01", "2026-02"))
  expect_true("purpose_food" %in% unname(analytics_active_purpose_choices(snapshot)))
  expect_false("purpose_inactive" %in% unname(analytics_active_purpose_choices(snapshot)))
  expect_false("flow_old" %in% unname(analytics_active_flow_choices(snapshot)))
  expect_setequal(analytics_food_purpose_ids(snapshot, "purpose_food"), c("purpose_food", "purpose_grocery"))
  expect_length(analytics_food_purpose_ids(snapshot, "purpose_inactive"), 0)
  expect_false(analytics_flow_mapping(snapshot, list(expense = "flow_a", income = "flow_a",
    transfer = "flow_c", refund = "flow_d"))$valid)
  mapping <- analytics_flow_mapping(snapshot, list(expense = "flow_a", income = "flow_b",
    transfer = "flow_c", refund = "flow_d"))
  expect_true(mapping$valid)
  expect_identical(mapping$mapping, list(expense = "flow_a", income = "flow_b",
    transfer = "flow_c", refund = "flow_d"))
})


test_that("validated Python analytics reports become privacy-minimized R lists", {
  observed <- NULL
  fake_builder <- function(snapshot, period, food_purpose_ids, flow_mapping) {
    observed <<- list(snapshot = snapshot, period = period,
      food_purpose_ids = food_purpose_ids, flow_mapping = flow_mapping)
    list(period = period, gross_purchase_amount = 80, gross_purchase_count = 3,
      food_numerator_amount = 20, food_numerator_count = 1, gross_amount_share = 0.25,
      gross_count_share = 1 / 3, classified_only_amount_share = 0.5,
      purpose_coverage_amount = 0.5, purpose_coverage_count = 2 / 3,
      excluded_income_amount = 100, excluded_transfer_amount = 30,
      excluded_refund_amount = 5, suppressed_reason = NULL,
      transaction_id = "private-tx", description = "private description", source_row = 99)
  }
  mapping <- list(expense = "flow-x", income = "flow-y", transfer = "flow-z", refund = "flow-r")
  report <- analytics_food_share_from_snapshot("snapshot-object", "2026-03",
    c("food-root", "food-leaf"), mapping, fake_builder)

  expect_equal(observed$period, "2026-03")
  expect_equal(observed$food_purpose_ids, list("food-root", "food-leaf"))
  expect_identical(observed$flow_mapping, mapping)
  expect_equal(report$gross_purchase_amount, 80)
  expect_equal(report$excluded_refund_amount, 5)
  expect_false(any(grepl("private-tx|private description|source_row", paste(unlist(report), collapse = " "))))
})


test_that("cluster controls pass period, count, seed, and mode and retain aggregate diagnostics", {
  observed <- NULL
  fake_builder <- function(snapshot, period, n_clusters, random_state, feature_mode) {
    observed <<- list(period = period, n_clusters = n_clusters,
      random_state = random_state, feature_mode = feature_mode)
    list(period = period, chosen_cluster_count = n_clusters, random_state = random_state,
      feature_mode = feature_mode, provisional = TRUE, quality = 12.5, stability = NULL,
      suppressed_reason = NULL, aggregate_descriptors = list(list(
        provisional_cluster_id = "provisional-0", member_count = 4, aggregate_mean = 27.5,
        transaction_id = "private-tx", description = "private description")),
      source_fingerprint = "synthetic-fingerprint")
  }

  report <- analytics_cluster_report_from_snapshot("snapshot", "2026-04", 3, 42,
    "spending_pattern", "synthetic-fingerprint", fake_builder)

  expect_identical(observed, list(period = "2026-04", n_clusters = 3L,
    random_state = 42L, feature_mode = "spending_pattern"))
  expect_equal(report$quality, 12.5)
  expect_equal(report$aggregate_descriptors[[1]]$member_count, 4L)
  expect_false(any(grepl("private-tx|private description", paste(unlist(report), collapse = " "))))
  expect_equal(report$source_fingerprint, "synthetic-fingerprint")
})


test_that("cluster drill-down conversion omits transaction identifiers and source coordinates", {
  rows <- analytics_cluster_members_from_python(list(
    list(date = "2026-04-02", description = "Synthetic local row", income = NULL,
      expenses = 20, transaction_id = "private-tx", source_sheet = "April", source_row = 8)
  ))

  expect_named(rows, c("date", "description", "income", "expenses"))
  expect_equal(rows$description[[1]], "Synthetic local row")
  expect_false(any(c("transaction_id", "source_row", "source_sheet") %in% names(rows)))
})
