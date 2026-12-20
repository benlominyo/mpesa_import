classification_review_rows <- function(snapshot) {
  transactions <- snapshot$transactions %||% list()
  if (!length(transactions)) {
    return(data.frame(transaction_id = character(), source_sheet = character(), source_row = integer(),
      description = character(), purpose_path = character(), merchant = character(), tags = I(list()),
      assignment_method = character(), review_status = character(), confidence = numeric(),
      rationale = character(), exception_reason = character(), stringsAsFactors = FALSE))
  }

  rows <- lapply(transactions, function(transaction) {
    tags <- transaction$tags %||% list()
    if (is.character(tags)) tags <- as.list(tags)
    data.frame(
      transaction_id = as.character(transaction$transaction_id %||% ""),
      source_sheet = as.character(transaction$source_sheet %||% ""),
      source_row = suppressWarnings(as.integer(transaction$source_row %||% NA_integer_)),
      description = as.character(transaction$description %||% ""),
      purpose_path = as.character(transaction$purpose_path %||% ""),
      merchant = as.character(transaction$merchant %||% ""),
      tags = I(list(as.character(unlist(tags, use.names = FALSE)))),
      assignment_method = as.character(transaction$assignment_method %||% ""),
      review_status = as.character(transaction$review_status %||% "pending"),
      confidence = suppressWarnings(as.numeric(transaction$confidence %||% NA_real_)),
      rationale = as.character(transaction$rationale %||% ""),
      exception_reason = as.character(transaction$exception_reason %||% ""),
      stringsAsFactors = FALSE
    )
  })
  do.call(rbind, rows)
}

filter_classification_tree <- function(taxonomy, selected_label_id) {
  nodes <- taxonomy %||% list()
  if (!length(nodes)) return(list())

  by_id <- list()
  for (node in nodes) by_id[[as.character(node$label_id)]] <- node

  keep <- character()
  current <- as.character(selected_label_id %||% "")
  while (nzchar(current) && !(current %in% keep)) {
    keep <- c(keep, current)
    node <- by_id[[current]]
    if (is.null(node)) break
    parent <- node$parent_id
    current <- if (is.null(parent) || is.na(parent)) "" else as.character(parent)
  }

  kept <- lapply(nodes, function(node) {
    node$label_id <- as.character(node$label_id)
    node$display_name <- as.character(node$display_name %||% "")
    node$parent_id <- if (is.null(node$parent_id)) "" else as.character(node$parent_id)
    node$active <- isTRUE(node$active)
    node
  })
  kept <- kept[vapply(kept, function(node) as.character(node$label_id) %in% keep, logical(1))]
  if (!length(kept)) return(data.frame(label_id = character(), display_name = character(), parent_id = character(), active = logical(), stringsAsFactors = FALSE))
  do.call(rbind, lapply(kept, function(node) data.frame(
    label_id = node$label_id,
    display_name = node$display_name,
    parent_id = node$parent_id,
    active = node$active,
    stringsAsFactors = FALSE
  )))
}

resolve_group_acceptance <- function(groups, accepted = FALSE) {
  if (!isTRUE(accepted)) return(list(accepted = FALSE, reason = "Group acceptance is not confirmed"))
  for (group in groups %||% list()) {
    counts <- group$legacy_label_counts %||% list()
    if (isTRUE(group$needs_row_review) || length(counts) > 1) {
      return(list(accepted = FALSE, reason = "Mixed legacy evidence requires row review"))
    }
  }
  list(accepted = TRUE, reason = "Consistent approved evidence")
}

classification_review_complete <- function(preview) {
  proposals <- preview$row_proposals %||% preview$proposals %||% list()
  if (!length(proposals)) return(TRUE)
  for (proposal in proposals) {
    assignment <- proposal$classification %||% NULL
    if (is.null(assignment)) return(FALSE)
    if (!identical(assignment$review_status %||% "pending", "owner-approved") ||
        !nzchar(as.character(assignment$purpose_leaf_id %||% ""))) return(FALSE)
  }
  TRUE
}

plain_python_snapshot <- function(value) {
  stopifnot(is.list(value))
  taxonomy <- lapply(value$taxonomy %||% list(), function(node) list(
    label_id = as.character(node$label_id %||% ""),
    display_name = as.character(node$display_name %||% ""),
    parent_id = if (is.null(node$parent_id)) NULL else as.character(node$parent_id),
    active = isTRUE(node$active)
  ))
  list(
    taxonomy = taxonomy,
    merchant_aliases = lapply(value$merchant_aliases %||% list(), function(alias) list(
      alias_id = as.character(alias$alias_id %||% ""),
      merchant_id = as.character(alias$merchant_id %||% ""),
      normalized_pattern = as.character(alias$normalized_pattern %||% ""),
      active = isTRUE(alias$active)
    )),
    transaction_labels = lapply(value$transaction_labels %||% list(), function(label) list(
      transaction_id = as.character(label$transaction_id %||% ""),
      dimension = as.character(label$dimension %||% ""),
      label_id = as.character(label$label_id %||% ""),
      review_status = as.character(label$review_status %||% "pending")
    ))
  )
}
