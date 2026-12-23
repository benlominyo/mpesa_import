.module_dir <- if (file.exists(file.path("R", "modules", "trends.R"))) file.path("R", "modules") else file.path("..", "..", "modules")
source(file.path(.module_dir, "python_bridge.R"))
source(file.path(.module_dir, "dashboard.R"))
source(file.path(.module_dir, "transactions.R"))
source(file.path(.module_dir, "trends.R"))
.repo_root <- normalizePath(file.path(.module_dir, "..", ".."), winslash = "/")

python_ready <- function() {
  ok <- tryCatch({ finance_initialize_python(.repo_root, NULL); TRUE }, error = function(error) FALSE)
  ok && reticulate::py_module_available("openpyxl")
}

synthetic_snapshot <- function() {
  fixtures <- reticulate::import("tests.fixtures.workbooks")
  pathlib <- reticulate::import("pathlib")
  path <- fixtures$create_supported_workbook(pathlib$Path(file.path(tempfile("trends"), "w.xlsx")))
  read_finance_snapshot(as.character(path), repo_root = .repo_root)
}

test_that("R trends are the Python trends in KES", {
  skip_if_not(python_ready(), "Python finance environment unavailable")
  snapshot <- synthetic_snapshot()
  trends_module <- reticulate::import("finance_workflow.trends")
  expected <- trends_module$monthly_trends(snapshot$python_snapshot$transactions)

  result <- finance_trends(snapshot$python_snapshot)

  expect_equal(result$totals$month, vapply(expected, function(t) t$period, character(1)))
  expect_equal(result$totals$income, vapply(expected, function(t) t$income_minor / 100, numeric(1)))
  expect_equal(result$totals$expenses, vapply(expected, function(t) t$expense_minor / 100, numeric(1)))
  expect_equal(names(result$totals), c("month", "income", "expenses", "net", "savings_rate", "expenses_3mo_avg", "expenses_mom_change"))
  expect_equal(names(result$unusual), c("month", "source_sheet", "source_row", "description", "expenses", "robust_z"))
})

test_that("R trends respect the month and category filters", {
  skip_if_not(python_ready(), "Python finance environment unavailable")
  snapshot <- synthetic_snapshot()
  rows <- normalize_ledger_rows(snapshot)
  category <- rows$category[nzchar(rows$category)][[1]]
  month <- rows$month[[1]]

  by_category <- finance_trends(snapshot$python_snapshot, category = category)
  by_month <- finance_trends(snapshot$python_snapshot, month = month)

  expect_equal(sum(by_category$totals$expenses), sum(rows$expenses[rows$category == category], na.rm = TRUE))
  expect_equal(by_month$totals$month, month)
})

test_that("empty selections give empty tables with the right columns", {
  skip_if_not(python_ready(), "Python finance environment unavailable")
  snapshot <- synthetic_snapshot()

  result <- finance_trends(snapshot$python_snapshot, category = "No such category")

  expect_equal(nrow(result$totals), 0L)
  expect_equal(nrow(result$unusual), 0L)
  expect_true("savings_rate" %in% names(result$totals))
})

test_that("a blank category selects the same rows as the R ledger filter", {
  skip_if_not(python_ready(), "Python finance environment unavailable")
  fixtures <- reticulate::import("tests.fixtures.workbooks")
  pathlib <- reticulate::import("pathlib")
  openpyxl <- reticulate::import("openpyxl")
  path <- as.character(fixtures$create_supported_workbook(pathlib$Path(file.path(tempfile("blank"), "w.xlsx"))))
  book <- openpyxl$load_workbook(path)
  cell <- book$`__getitem__`("January")$`__getitem__`("D4")
  reticulate::py_set_attr(cell, "value", NULL)
  book$save(path)
  snapshot <- read_finance_snapshot(path, repo_root = .repo_root)
  rows <- normalize_ledger_rows(snapshot)
  expect_true(any(rows$category == ""))

  result <- finance_trends(snapshot$python_snapshot, category = "")

  blank <- rows[rows$category == "", , drop = FALSE]
  expect_gt(nrow(result$totals), 0L)
  expect_equal(sum(result$totals$income), sum(blank$income, na.rm = TRUE))
  expect_equal(sum(result$totals$expenses), sum(blank$expenses, na.rm = TRUE))
})
