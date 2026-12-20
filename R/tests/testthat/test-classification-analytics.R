source("../../modules/dashboard.R")


test_that("R consumes aggregate analytics only", {
  report <- list(
    period = "2026-01",
    gross_purchase_amount = 150,
    gross_purchase_count = 2,
    food_numerator_amount = 100,
    food_numerator_count = 1,
    gross_amount_share = 2 / 3,
    gross_count_share = 0.5,
    classified_only_amount_share = 2 / 3,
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
