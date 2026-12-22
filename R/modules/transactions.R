month_key <- function(date) {
  if (!length(date)) return(character())
  parse_one <- function(text) {
    if (is.na(text) || !nzchar(text)) return(as.Date(NA))
    tryCatch(as.Date(text, tryFormats = c("%Y-%m-%d", "%Y-%m-%d %H:%M:%S")),
      error = function(error) as.Date(NA))
  }
  parsed <- if (inherits(date, "Date")) date else do.call(c, lapply(as.character(date), parse_one))
  out <- format(parsed, "%Y-%m")
  out[is.na(parsed)] <- ""
  out
}

# Python already parsed the date against its sheet; use that period, else the ISO date.
ledger_row_month <- function(transaction) {
  period <- as.character(transaction$period %||% "")
  if (length(period) == 1L && grepl("^[0-9]{4}-[0-9]{2}$", period)) return(period)
  tryCatch(month_key(as.character(transaction$date %||% "")), error = function(error) "")
}

normalize_ledger_rows <- function(snapshot) {
  transactions <- snapshot$transactions %||% list()
  if (length(transactions) == 0) {
    return(data.frame(source_sheet = character(), source_row = integer(), date = character(),
      month = character(), description = character(), category = character(), income = numeric(), expenses = numeric(),
      stringsAsFactors = FALSE))
  }

  rows <- lapply(transactions, function(transaction) {
    data.frame(
      source_sheet = as.character(transaction$source_sheet %||% ""),
      source_row = suppressWarnings(as.integer(transaction$source_row %||% NA_integer_)),
      date = as.character(transaction$date %||% ""),
      month = ledger_row_month(transaction),
      description = as.character(transaction$description %||% ""),
      category = as.character(transaction$category %||% ""),
      income = suppressWarnings(as.numeric(transaction$income %||% NA_real_)),
      expenses = suppressWarnings(as.numeric(transaction$expenses %||% NA_real_)),
      stringsAsFactors = FALSE
    )
  })
  do.call(rbind, rows)
}

`%||%` <- function(left, right) {
  if (is.null(left) || (length(left) == 1 && is.na(left))) right else left
}
