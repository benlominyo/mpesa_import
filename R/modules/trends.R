# Base-R trend analytics over normalize_ledger_rows() output. Read-only; no packages beyond stats.

.trend_totals_columns <- c("month", "income", "expenses", "net", "savings_rate", "expenses_3mo_avg", "expenses_mom_change")
.trend_unusual_columns <- c("month", "source_sheet", "source_row", "description", "expenses", "robust_z")

trend_monthly_totals <- function(rows) {
  rows <- rows[!is.na(rows$month) & nzchar(rows$month), , drop = FALSE]
  if (!nrow(rows)) {
    empty <- as.data.frame(stats::setNames(replicate(length(.trend_totals_columns), numeric(), simplify = FALSE),
      .trend_totals_columns))
    empty$month <- character()
    return(empty)
  }
  months <- sort(unique(rows$month))
  income <- vapply(months, function(m) sum(rows$income[rows$month == m], na.rm = TRUE), numeric(1), USE.NAMES = FALSE)
  expenses <- vapply(months, function(m) sum(rows$expenses[rows$month == m], na.rm = TRUE), numeric(1), USE.NAMES = FALSE)
  net <- income - expenses
  # Trailing window: each month averages itself and the two before it.
  # stats::filter needs at least as many points as the window.
  average <- if (length(expenses) >= 3) as.numeric(stats::filter(expenses, rep(1 / 3, 3), sides = 1)) else rep(NA_real_, length(expenses))
  data.frame(
    month = months,
    income = income,
    expenses = expenses,
    net = net,
    savings_rate = ifelse(income == 0, NA_real_, net / income),
    expenses_3mo_avg = average,
    expenses_mom_change = c(NA_real_, diff(expenses)),
    stringsAsFactors = FALSE
  )
}

# Robust z-score (Iglewicz and Hoaglin): 0.6745 * (x - median) / MAD, per month.
trend_unusual_expenses <- function(rows, threshold = 3.5, min_rows = 5) {
  empty <- data.frame(month = character(), source_sheet = character(), source_row = integer(),
    description = character(), expenses = numeric(), robust_z = numeric(), stringsAsFactors = FALSE)
  spend <- rows[!is.na(rows$expenses) & rows$expenses > 0 & !is.na(rows$month) & nzchar(rows$month), , drop = FALSE]
  if (!nrow(spend)) return(empty)
  flagged <- lapply(split(spend, spend$month), function(group) {
    if (nrow(group) < min_rows) return(NULL)
    spread <- stats::mad(group$expenses, constant = 1)
    if (spread == 0) return(NULL)
    z <- 0.6745 * (group$expenses - stats::median(group$expenses)) / spread
    keep <- z > threshold
    if (!any(keep)) return(NULL)
    data.frame(month = group$month[keep], source_sheet = group$source_sheet[keep],
      source_row = group$source_row[keep], description = group$description[keep],
      expenses = group$expenses[keep], robust_z = round(z[keep], 2), stringsAsFactors = FALSE)
  })
  out <- do.call(rbind, Filter(Negate(is.null), flagged))
  if (is.null(out)) return(empty)
  out <- out[order(-out$robust_z), .trend_unusual_columns, drop = FALSE]
  rownames(out) <- NULL
  out
}
