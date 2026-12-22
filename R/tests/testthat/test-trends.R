source("../../modules/trends.R")

rows_of <- function(month, income, expenses, description = "Synthetic row") {
  n <- length(month)
  data.frame(source_sheet = month, source_row = seq_len(n) + 3L, date = sprintf("%s-01", month), month = month,
    description = rep(description, length.out = n), category = rep("", n), income = income, expenses = expenses,
    stringsAsFactors = FALSE)
}

test_that("monthly totals compute net, savings rate, 3-month average and change", {
  rows <- rows_of(c("2026-01", "2026-01", "2026-02", "2026-03", "2026-03"),
    income = c(1000, NA, NA, 2000, NA), expenses = c(NA, 600, 300, NA, 900))
  totals <- trend_monthly_totals(rows)
  expect_equal(totals$month, c("2026-01", "2026-02", "2026-03"))
  expect_equal(totals$income, c(1000, 0, 2000))
  expect_equal(totals$expenses, c(600, 300, 900))
  expect_equal(totals$net, c(400, -300, 1100))
  expect_equal(totals$savings_rate, c(0.4, NA, 0.55))
  expect_equal(totals$expenses_3mo_avg, c(NA, NA, 600))
  expect_equal(totals$expenses_mom_change, c(NA, -300, 600))
})

test_that("monthly totals sort months and drop rows without a month", {
  rows <- rows_of(c("2026-03", "", "2026-01"), income = c(NA, 5, NA), expenses = c(10, NA, 20))
  expect_equal(trend_monthly_totals(rows)$month, c("2026-01", "2026-03"))
})

test_that("unusual expenses flag a clear outlier and skip thin or flat months", {
  rows <- rbind(
    rows_of(rep("2026-01", 6), income = NA, expenses = c(100, 110, 95, 105, 98, 2000)),
    rows_of(rep("2026-02", 4), income = NA, expenses = c(10, 10, 10, 5000)),
    rows_of(rep("2026-03", 6), income = NA, expenses = rep(50, 6))
  )
  flagged <- trend_unusual_expenses(rows)
  expect_equal(flagged$month, "2026-01")
  expect_equal(flagged$expenses, 2000)
  expect_true(flagged$robust_z > 3.5)
  expect_named(flagged, c("month", "source_sheet", "source_row", "description", "expenses", "robust_z"))
})

test_that("empty input returns empty frames with the documented columns", {
  empty <- rows_of(character(), income = numeric(), expenses = numeric())
  expect_named(trend_monthly_totals(empty),
    c("month", "income", "expenses", "net", "savings_rate", "expenses_3mo_avg", "expenses_mom_change"))
  expect_equal(nrow(trend_monthly_totals(empty)), 0)
  expect_named(trend_unusual_expenses(empty), c("month", "source_sheet", "source_row", "description", "expenses", "robust_z"))
  expect_equal(nrow(trend_unusual_expenses(empty)), 0)
})
