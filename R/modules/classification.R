classification_taxonomy <- function(snapshot) {
  snapshot$taxonomy_nodes %||% snapshot$taxonomy %||% list()
}

classification_nodes_by_id <- function(taxonomy) {
  nodes <- list()
  for (node in taxonomy %||% list()) {
    id <- as.character(node$label_id %||% "")
    if (nzchar(id)) nodes[[id]] <- node
  }
  nodes
}

classification_node_path <- function(label_id, nodes) {
  current <- as.character(label_id %||% "")
  path <- character()
  seen <- character()
  while (nzchar(current)) {
    if (current %in% seen) return("")
    seen <- c(seen, current)
    node <- nodes[[current]]
    if (is.null(node) || !isTRUE(node$active) || !identical(as.character(node$dimension %||% ""), "purpose")) return("")
    display <- as.character(node$display_name %||% "")
    if (!nzchar(display)) return("")
    path <- c(display, path)
    parent <- node$parent_id
    current <- if (is.null(parent) || !length(parent) || is.na(parent[[1]]) || !nzchar(as.character(parent[[1]]))) "" else as.character(parent[[1]])
  }
  paste(path, collapse = " > ")
}

classification_review_choices <- function(snapshot) {
  taxonomy <- classification_taxonomy(snapshot)
  nodes <- classification_nodes_by_id(taxonomy)
  active_nodes <- Filter(function(node) isTRUE(node$active), taxonomy)
  root_node <- function(node) {
    parent <- node$parent_id
    is.null(parent) || !length(parent) || is.na(parent[[1]]) || !nzchar(as.character(parent[[1]]))
  }

  purpose <- Filter(function(node) {
    identical(as.character(node$dimension %||% ""), "purpose") &&
      !any(vapply(active_nodes, function(child) {
        identical(as.character(child$dimension %||% ""), "purpose") &&
          identical(as.character(child$parent_id %||% ""), as.character(node$label_id %||% ""))
      }, logical(1))) && nzchar(classification_node_path(node$label_id, nodes))
  }, active_nodes)
  flow <- Filter(function(node) identical(as.character(node$dimension %||% ""), "flow") && root_node(node), active_nodes)
  tags <- Filter(function(node) identical(as.character(node$dimension %||% ""), "tag") && root_node(node), active_nodes)

  named_choices <- function(records, path = FALSE) {
    if (!length(records)) return(stats::setNames(character(), character()))
    labels <- vapply(records, function(node) {
      if (path) classification_node_path(node$label_id, nodes) else as.character(node$display_name %||% "")
    }, character(1))
    ids <- vapply(records, function(node) as.character(node$label_id), character(1))
    stats::setNames(ids, labels)
  }
  merchants <- Filter(function(item) isTRUE(item$active), snapshot$merchants %||% list())
  merchant_choices <- if (length(merchants)) stats::setNames(
    vapply(merchants, function(item) as.character(item$merchant_id), character(1)),
    vapply(merchants, function(item) as.character(item$display_name %||% item$merchant_id), character(1))
  ) else stats::setNames(character(), character())

  list(purpose = named_choices(purpose, path = TRUE), flow = named_choices(flow),
    tag = named_choices(tags), merchant = merchant_choices)
}

classification_optional_id <- function(value) {
  if (is.null(value) || !length(value) || is.na(value[[1]])) return(NULL)
  normalized <- trimws(as.character(value[[1]]))
  if (!nzchar(normalized)) NULL else normalized
}

classification_optional_ids <- function(values) {
  if (is.null(values) || !length(values)) return(character())
  normalized <- trimws(as.character(values))
  unique(normalized[!is.na(normalized) & nzchar(normalized)])
}

classification_import_decision <- function(transaction_id, proposal_index, flow_id = NULL,
    purpose_leaf_id = NULL, tag_ids = NULL, merchant_id = NULL, owner_approved = FALSE,
    duplicate_decision = NULL) {
  list(
    transaction_id = as.character(transaction_id %||% ""),
    proposal_index = as.integer(proposal_index),
    flow_id = classification_optional_id(flow_id),
    purpose_leaf_id = classification_optional_id(purpose_leaf_id),
    tag_ids = classification_optional_ids(tag_ids),
    merchant_id = classification_optional_id(merchant_id),
    owner_approved = isTRUE(owner_approved),
    duplicate_decision = classification_optional_id(duplicate_decision)
  )
}

classification_review_rows <- function(snapshot) {
  transactions <- snapshot$transactions %||% list()
  empty <- data.frame(transaction_id = character(), source_sheet = character(), source_row = integer(),
    date = character(), description = character(), purpose_path = character(), flow = character(),
    suggested_merchant = character(), assignment_method = character(), review_status = character(),
    exception_reason = character(), pending = logical(),
    stringsAsFactors = FALSE)
  empty$tags <- I(list())
  if (!length(transactions)) return(empty)

  nodes <- classification_nodes_by_id(classification_taxonomy(snapshot))
  active_taxonomy <- Filter(function(node) isTRUE(node$active), classification_taxonomy(snapshot))
  valid_dimension_node <- function(node, dimension, id) {
    if (is.null(node) || !isTRUE(node$active) || !identical(as.character(node$dimension %||% ""), dimension)) return(FALSE)
    parent <- node$parent_id
    if (dimension %in% c("flow", "tag") && !(is.null(parent) || !length(parent) || is.na(parent[[1]]) || !nzchar(as.character(parent[[1]])))) return(FALSE)
    if (identical(dimension, "purpose")) {
      if (!nzchar(classification_node_path(id, nodes))) return(FALSE)
      has_child <- any(vapply(active_taxonomy, function(candidate) {
        identical(as.character(candidate$dimension %||% ""), "purpose") &&
          identical(as.character(candidate$parent_id %||% ""), as.character(id))
      }, logical(1)))
      if (has_child) return(FALSE)
    }
    TRUE
  }
  labels <- snapshot$transaction_labels %||% list()
  merchants <- snapshot$merchants %||% list()
  normalize_text <- function(text) {
    normalized <- gsub("[^a-z0-9]+", " ", tolower(as.character(text %||% "")), perl = TRUE)
    trimws(gsub(" +", " ", normalized))
  }
  # Normalize alias patterns once per call, not once per transaction row.
  alias_index <- lapply(snapshot$merchant_aliases %||% list(), function(alias) list(
    active = isTRUE(alias$active),
    pattern = normalize_text(alias$normalized_pattern),
    match_type = as.character(alias$match_type %||% "exact"),
    merchant_id = as.character(alias$merchant_id %||% "")
  ))

  label_value <- function(transaction_id, dimension) {
    found <- Filter(function(label) {
      identical(as.character(label$transaction_id %||% ""), transaction_id) &&
        identical(as.character(label$dimension %||% ""), dimension)
    }, labels)
    if (!length(found)) return(list(value = "Unassigned", label_id = "", status = "pending", method = "", pending = TRUE, present = FALSE, issue = ""))
    if (length(found) > 1L) return(list(value = "Unassigned", label_id = "", status = "pending", method = "", pending = TRUE, present = TRUE, issue = paste("Multiple", dimension, "labels require review")))
    label <- found[[1]]
    id <- as.character(label$label_id %||% "")
    node <- nodes[[id]]
    valid <- valid_dimension_node(node, dimension, id)
    value <- if (valid) as.character(node$display_name %||% "Unassigned") else "Unassigned"
    list(value = value, label_id = id,
      status = as.character(label$review_status %||% "pending"),
      method = as.character(label$assignment_method %||% ""),
      pending = !valid || !identical(label$review_status %||% "pending", "owner-approved"),
      present = TRUE,
      issue = if (!valid) paste("Invalid or inactive", dimension, "link") else "")
  }
  purpose_path_for <- function(purpose) {
    if (identical(purpose$value, "Unassigned") || !nzchar(purpose$label_id)) return("Unassigned")
    path <- classification_node_path(purpose$label_id, nodes)
    if (!nzchar(path)) "Unassigned" else path
  }
  resolve_merchant <- function(description) {
    normalized <- normalize_text(description)
    if (!nzchar(normalized)) return(list(value = "Unassigned", issue = ""))
    matches <- Filter(function(alias) {
      if (!alias$active || !nzchar(alias$pattern)) return(FALSE)
      if (identical(alias$match_type, "exact")) identical(normalized, alias$pattern) else
        if (identical(alias$match_type, "prefix")) startsWith(normalized, alias$pattern) else FALSE
    }, alias_index)
    if (length(matches) > 1L) return(list(value = "Unassigned", issue = "Ambiguous merchant aliases"))
    merchant_ids <- vapply(matches, function(alias) alias$merchant_id, character(1))
    merchant_ids <- merchant_ids[nzchar(merchant_ids)]
    if (!length(merchant_ids)) return(list(value = "Unassigned", issue = ""))
    if (length(merchant_ids) != 1L) return(list(value = "Unassigned", issue = "Ambiguous merchant alias"))
    found <- Filter(function(item) isTRUE(item$active) && identical(as.character(item$merchant_id), merchant_ids[[1]]), merchants)
    if (length(found) != 1L) return(list(value = "Unassigned", issue = "Merchant alias has no unique active merchant"))
    list(value = as.character(found[[1]]$display_name %||% found[[1]]$merchant_id), issue = "")
  }

  rows <- lapply(transactions, function(transaction) {
    tx_id <- as.character(transaction$transaction_id %||% "")
    purpose <- label_value(tx_id, "purpose")
    flow <- label_value(tx_id, "flow")
    tag_labels <- Filter(function(label) identical(as.character(label$transaction_id %||% ""), tx_id) &&
      identical(as.character(label$dimension %||% ""), "tag"), labels)
    tag_valid <- vapply(tag_labels, function(label) {
      id <- as.character(label$label_id %||% "")
      node <- nodes[[id]]
      valid_dimension_node(node, "tag", id)
    }, logical(1))
    tag_values <- vapply(tag_labels, function(label) {
      id <- as.character(label$label_id %||% "")
      node <- nodes[[id]]
      if (!valid_dimension_node(node, "tag", id)) "Unassigned" else as.character(node$display_name %||% "Unassigned")
    }, character(1))
    merchant <- resolve_merchant(transaction$description)
    methods <- unique(Filter(nzchar, c(purpose$method, flow$method,
      vapply(tag_labels, function(label) as.character(label$assignment_method %||% ""), character(1)))))
    statuses <- c(purpose$status, if (flow$present) flow$status else character(),
      vapply(tag_labels, function(label) as.character(label$review_status %||% "pending"), character(1)))
    pending <- isTRUE(purpose$pending) || (flow$present && isTRUE(flow$pending)) ||
      any(!tag_valid) || any(statuses != "owner-approved")
    exceptions <- Filter(nzchar, c(purpose$issue, flow$issue, merchant$issue,
      if (isTRUE(purpose$pending)) "Purpose requires review" else "",
      if (flow$present && isTRUE(flow$pending) && !nzchar(flow$issue)) "Flow requires review" else "",
      if (any(!tag_valid)) "Invalid or inactive Tag link" else "",
      if (any(vapply(tag_labels, function(label) !identical(label$review_status %||% "pending", "owner-approved"), logical(1)))) "Tag requires review" else ""))
    data.frame(transaction_id = tx_id,
      source_sheet = as.character(transaction$source_sheet %||% ""),
      source_row = suppressWarnings(as.integer(transaction$source_row %||% NA_integer_)),
      date = as.character(transaction$date %||% ""), description = as.character(transaction$description %||% ""),
      purpose_path = purpose_path_for(purpose), flow = flow$value, suggested_merchant = merchant$value,
      assignment_method = paste(methods, collapse = ", "),
      review_status = if (pending) "pending" else "owner-approved",
      exception_reason = paste(unique(exceptions), collapse = "; "), pending = pending,
      stringsAsFactors = FALSE, tags = I(list(unname(tag_values))))
  })
  do.call(rbind, rows)
}

classification_review_complete <- function(preview) {
  proposals <- preview$row_proposals %||% preview$proposals %||% list()
  duplicates <- preview$duplicate_candidates %||% list()
  active_purpose_ids <- as.character(unlist(preview$active_purpose_leaf_ids %||% character(), use.names = FALSE))
  skipped <- integer()
  for (candidate in duplicates) {
    decision <- as.character(candidate$decision %||% "")
    if (!decision %in% c("import", "skip")) return(FALSE)
    index <- suppressWarnings(as.integer(candidate$proposal_index %||% NA_integer_))
    if (is.na(index) || index < 0L || index >= length(proposals)) return(FALSE)
    if (identical(decision, "skip")) skipped <- c(skipped, index)
  }
  if (!length(proposals)) return(TRUE)
  for (index in seq_along(proposals)) {
    zero_index <- index - 1L
    proposal <- proposals[[index]]
    if (isTRUE(proposal$duplicate_candidate) && !any(vapply(duplicates, function(candidate) {
      identical(as.integer(candidate$proposal_index %||% -1L), zero_index) &&
        as.character(candidate$decision %||% "") %in% c("import", "skip")
    }, logical(1)))) return(FALSE)
    if (zero_index %in% skipped) next
    assignment <- proposal$classification %||% NULL
    purpose_id <- as.character(assignment$purpose_leaf_id %||% "")
    if (is.null(assignment) || !identical(assignment$review_status %||% "pending", "owner-approved") ||
        !nzchar(purpose_id) || !(purpose_id %in% active_purpose_ids)) return(FALSE)
  }
  TRUE
}
