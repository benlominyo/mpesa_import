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
      month = tryCatch({
        date_text <- as.character(transaction$date %||% "")
        parsed <- as.Date(date_text, tryFormats = c("%Y-%m-%d", "%Y-%m-%d %H:%M:%S"))
        if (is.na(parsed)) "" else format(parsed, "%B")
      }, error = function(error) ""),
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

should_refresh_snapshot <- function(last_mtime, current_mtime, user_action = FALSE) {
  isTRUE(user_action) || !identical(last_mtime, current_mtime)
}
