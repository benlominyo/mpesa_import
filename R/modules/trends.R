# Trend tables for the dashboard. The numbers come from finance_workflow.trends,
# the same Python code the web Analytics page uses, so R and web always agree.

.trend_totals_columns <- c("month", "income", "expenses", "net", "savings_rate", "expenses_3mo_avg", "expenses_mom_change")
.trend_unusual_columns <- c("month", "source_sheet", "source_row", "description", "expenses", "robust_z")

.trend_kes <- function(minor) if (is.null(minor)) NA_real_ else as.numeric(minor) / 100
.trend_number <- function(value) if (is.null(value)) NA_real_ else as.numeric(value)

# python_snapshot: the Python WorkbookSnapshot read_finance_snapshot() keeps. "All" or NULL means no filter.
finance_trends <- function(python_snapshot, month = NULL, category = NULL) {
  if (identical(month, "All")) month <- NULL
  if (identical(category, "All")) category <- NULL
  trends <- reticulate::import("finance_workflow.trends", convert = FALSE)
  rows <- trends$filter_transactions(python_snapshot, period = month, category = category)
  field <- function(item, name) reticulate::py_to_r(reticulate::py_get_attr(item, name))

  totals <- lapply(reticulate::iterate(trends$monthly_trends(rows)), function(item) data.frame(
    month = field(item, "period"),
    income = .trend_kes(field(item, "income_minor")),
    expenses = .trend_kes(field(item, "expense_minor")),
    net = .trend_kes(field(item, "net_minor")),
    savings_rate = .trend_number(field(item, "savings_rate")),
    expenses_3mo_avg = .trend_kes(field(item, "expense_3mo_avg_minor")),
    expenses_mom_change = .trend_kes(field(item, "expense_mom_change_minor")),
    stringsAsFactors = FALSE
  ))
  unusual <- lapply(reticulate::iterate(trends$unusual_expenses(rows)), function(item) data.frame(
    month = field(item, "period"),
    source_sheet = field(item, "source_sheet"),
    source_row = as.integer(field(item, "source_row")),
    description = field(item, "description"),
    expenses = .trend_kes(field(item, "expense_minor")),
    robust_z = .trend_number(field(item, "robust_z")),
    stringsAsFactors = FALSE
  ))

  empty_totals <- data.frame(month = character(), income = numeric(), expenses = numeric(), net = numeric(),
    savings_rate = numeric(), expenses_3mo_avg = numeric(), expenses_mom_change = numeric(), stringsAsFactors = FALSE)
  empty_unusual <- data.frame(month = character(), source_sheet = character(), source_row = integer(),
    description = character(), expenses = numeric(), robust_z = numeric(), stringsAsFactors = FALSE)
  list(
    totals = if (length(totals)) do.call(rbind, totals)[.trend_totals_columns] else empty_totals,
    unusual = if (length(unusual)) do.call(rbind, unusual)[.trend_unusual_columns] else empty_unusual
  )
}
