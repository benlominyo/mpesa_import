dashboard_food_share_summary <- function(report) {
  stopifnot(is.list(report))
  list(
    period = as.character(report$period %||% ""),
    gross_purchase_amount = suppressWarnings(as.numeric(report$gross_purchase_amount %||% 0)),
    gross_purchase_count = suppressWarnings(as.integer(report$gross_purchase_count %||% 0)),
    food_numerator_amount = suppressWarnings(as.numeric(report$food_numerator_amount %||% 0)),
    food_numerator_count = suppressWarnings(as.integer(report$food_numerator_count %||% 0)),
    gross_amount_share = suppressWarnings(as.numeric(report$gross_amount_share %||% NA_real_)),
    gross_count_share = suppressWarnings(as.numeric(report$gross_count_share %||% NA_real_)),
    classified_only_amount_share = suppressWarnings(as.numeric(report$classified_only_amount_share %||% NA_real_)),
    gross_amount_denominator_label = "all included Expense-flow purchase amount",
    gross_count_denominator_label = "all included Expense-flow purchase count",
    classified_only_denominator_label = "Purpose-classified included Expense-flow purchase amount",
    purpose_coverage_amount = suppressWarnings(as.numeric(report$purpose_coverage_amount %||% 0)),
    purpose_coverage_count = suppressWarnings(as.numeric(report$purpose_coverage_count %||% 0)),
    excluded_income_amount = suppressWarnings(as.numeric(report$excluded_income_amount %||% 0)),
    excluded_transfer_amount = suppressWarnings(as.numeric(report$excluded_transfer_amount %||% 0)),
    excluded_refund_amount = suppressWarnings(as.numeric(report$excluded_refund_amount %||% 0)),
    suppressed_reason = as.character(report$suppressed_reason %||% "")
  )
}

dashboard_food_share_text <- function(summary) {
  stopifnot(is.list(summary))
  reason <- as.character(summary$suppressed_reason %||% "")
  if (nzchar(reason)) return(paste("Food share suppressed:", reason))
  percent <- function(value) {
    value <- suppressWarnings(as.numeric(value))
    if (length(value) != 1L || is.na(value)) "not available (no denominator)" else sprintf("%.1f%%", value * 100)
  }
  amount <- function(value) format(suppressWarnings(as.numeric(value %||% 0)), big.mark = ",", scientific = FALSE, trim = TRUE)
  paste(
    paste0("Period: ", summary$period),
    paste0("Included Expense-flow purchases: ", summary$gross_purchase_count, " totaling ", amount(summary$gross_purchase_amount)),
    paste0("Food numerator: ", summary$food_numerator_count, " purchases totaling ", amount(summary$food_numerator_amount)),
    paste0("Food share of ", summary$gross_amount_denominator_label, ": ", percent(summary$gross_amount_share)),
    paste0("Food share of ", summary$gross_count_denominator_label, ": ", percent(summary$gross_count_share)),
    paste0("Food share of ", summary$classified_only_denominator_label, ": ", percent(summary$classified_only_amount_share)),
    paste0("Purpose coverage: ", percent(summary$purpose_coverage_amount), " by amount; ", percent(summary$purpose_coverage_count), " by count"),
    paste0("Excluded income: ", amount(summary$excluded_income_amount)),
    paste0("Excluded transfers: ", amount(summary$excluded_transfer_amount)),
    paste0("Excluded refunds: ", amount(summary$excluded_refund_amount)),
    sep = "\n"
  )
}

dashboard_cluster_summary <- function(report) {
  stopifnot(is.list(report))
  list(
    period = as.character(report$period %||% ""),
    chosen_cluster_count = suppressWarnings(as.integer(report$chosen_cluster_count %||% 0)),
    random_state = suppressWarnings(as.integer(report$random_state %||% 42L)),
    feature_mode = as.character(report$feature_mode %||% "text_merchant"),
    provisional = isTRUE(report$provisional),
    status = "Provisional exploration only",
    quality = suppressWarnings(as.numeric(report$quality %||% NA_real_)),
    stability = suppressWarnings(as.numeric(report$stability %||% NA_real_)),
    suppressed_reason = as.character(report$suppressed_reason %||% ""),
    aggregate_descriptors = lapply(report$aggregate_descriptors %||% list(), function(item) list(
      provisional_cluster_id = as.character(item$provisional_cluster_id %||% ""),
      member_count = suppressWarnings(as.integer(item$member_count %||% 0)),
      aggregate_mean = suppressWarnings(as.numeric(item$aggregate_mean %||% NA_real_))
    ))
  )
}

dashboard_cluster_descriptor_table <- function(summary) {
  descriptors <- summary$aggregate_descriptors %||% list()
  if (!length(descriptors)) return(data.frame(
    provisional_cluster_id = character(), member_count = integer(), aggregate_mean = numeric(),
    stringsAsFactors = FALSE
  ))
  do.call(rbind, lapply(descriptors, function(item) data.frame(
    provisional_cluster_id = as.character(item$provisional_cluster_id %||% ""),
    member_count = as.integer(item$member_count %||% 0),
    aggregate_mean = as.numeric(item$aggregate_mean %||% NA_real_),
    stringsAsFactors = FALSE
  )))
}

dashboard_cluster_summary_text <- function(summary) {
  stopifnot(is.list(summary))
  details <- c(
    paste0(summary$status, " for ", summary$period),
    paste0("Clusters: ", summary$chosen_cluster_count,
      " | seed: ", summary$random_state, " | features: ", summary$feature_mode),
    if (!is.na(summary$quality)) paste0("K-means inertia diagnostic: ", format(summary$quality, scientific = FALSE)) else NULL,
    if (nzchar(summary$suppressed_reason)) paste0("Suppressed: ", summary$suppressed_reason) else NULL
  )
  paste(details, collapse = "\n")
}

analytics_root_node <- function(node) {
  parent <- node$parent_id
  is.null(parent) || !length(parent) || is.na(parent[[1]]) || !nzchar(as.character(parent[[1]]))
}

analytics_active_flow_choices <- function(snapshot) {
  flows <- Filter(function(node) isTRUE(node$active) && identical(as.character(node$dimension %||% ""), "flow") &&
      analytics_root_node(node),
    .analytics_taxonomy_nodes(snapshot))
  if (!length(flows)) return(stats::setNames(character(), character()))
  ids <- vapply(flows, function(node) as.character(node$label_id %||% ""), character(1))
  labels <- vapply(flows, function(node) paste0(as.character(node$display_name %||% "Flow"), " [", node$label_id, "]"), character(1))
  stats::setNames(ids, labels)
}

analytics_period_choices <- function(snapshot) {
  periods <- vapply(snapshot$transactions %||% list(), function(transaction) {
    period <- as.character(transaction$period %||% "")
    if (!grepl("^[0-9]{4}-[0-9]{2}$", period)) {
      date <- as.character(transaction$date %||% "")
      period <- if (grepl("^[0-9]{4}-[0-9]{2}", date)) substr(date, 1, 7) else ""
    }
    period
  }, character(1))
  sort(unique(periods[nzchar(periods)]))
}

.analytics_taxonomy_nodes <- function(snapshot) {
  snapshot$taxonomy_nodes %||% snapshot$taxonomy %||% list()
}

.analytics_purpose_path <- function(node, nodes_by_id) {
  current <- as.character(node$label_id %||% "")
  path <- character()
  seen <- character()
  while (nzchar(current)) {
    if (current %in% seen || is.null(nodes_by_id[[current]])) return("")
    seen <- c(seen, current)
    current_node <- nodes_by_id[[current]]
    if (!isTRUE(current_node$active) || !identical(as.character(current_node$dimension), "purpose")) return("")
    display <- as.character(current_node$display_name %||% "")
    if (!nzchar(display)) return("")  # same rule as classification_node_path: a blank segment voids the path
    path <- c(display, path)
    parent <- current_node$parent_id
    current <- if (is.null(parent) || !length(parent) || is.na(parent[[1]]) || !nzchar(as.character(parent[[1]]))) "" else as.character(parent[[1]])
  }
  paste(path, collapse = " > ")
}

analytics_active_purpose_choices <- function(snapshot) {
  nodes <- .analytics_taxonomy_nodes(snapshot)
  ids <- vapply(nodes, function(node) as.character(node$label_id %||% ""), character(1))
  by_id <- stats::setNames(nodes, ids)
  choices <- Filter(function(node) isTRUE(node$active) && identical(as.character(node$dimension %||% ""), "purpose"), nodes)
  if (!length(choices)) return(stats::setNames(character(), character()))
  choice_ids <- vapply(choices, function(node) as.character(node$label_id), character(1))
  labels <- vapply(choices, function(node) {
    path <- .analytics_purpose_path(node, by_id)
    paste0(if (nzchar(path)) path else as.character(node$display_name %||% "Purpose"), " [", node$label_id, "]")
  }, character(1))
  stats::setNames(choice_ids, labels)
}

analytics_food_purpose_ids <- function(snapshot, selected_root_id) {
  root_id <- as.character(selected_root_id %||% "")
  nodes <- .analytics_taxonomy_nodes(snapshot)
  by_id <- stats::setNames(nodes, vapply(nodes, function(node) as.character(node$label_id %||% ""), character(1)))
  root <- by_id[[root_id]]
  if (!nzchar(root_id) || is.null(root) || !isTRUE(root$active) || !identical(as.character(root$dimension %||% ""), "purpose")) return(character())
  included <- root_id
  repeat {
    children <- vapply(nodes, function(node) {
      isTRUE(node$active) && identical(as.character(node$dimension %||% ""), "purpose") &&
        as.character(node$parent_id %||% "") %in% included
    }, logical(1))
    next_ids <- vapply(nodes[children], function(node) as.character(node$label_id), character(1))
    expanded <- unique(c(included, next_ids))
    if (length(expanded) == length(included)) break
    included <- expanded
  }
  included
}

analytics_flow_mapping <- function(snapshot, selections) {
  required <- c("expense", "income", "transfer", "refund")
  if (!is.list(selections) || !setequal(names(selections), required)) {
    return(list(valid = FALSE, reason = "Select a Flow ID for expense, income, transfer, and refund."))
  }
  values <- vapply(required, function(key) as.character(selections[[key]] %||% ""), character(1))
  if (any(!nzchar(values))) return(list(valid = FALSE, reason = "Select all four Flow meanings; no semantic ID is inferred."))
  if (anyDuplicated(values)) return(list(valid = FALSE, reason = "Choose four distinct active Flow IDs."))
  active_flow_ids <- vapply(Filter(function(node) isTRUE(node$active) && identical(as.character(node$dimension %||% ""), "flow") &&
      analytics_root_node(node),
    .analytics_taxonomy_nodes(snapshot)), function(node) as.character(node$label_id), character(1))
  if (any(!values %in% active_flow_ids)) return(list(valid = FALSE, reason = "Each selection must be an active Flow ID."))
  list(valid = TRUE, reason = "", mapping = as.list(stats::setNames(values, required)))
}

analytics_request_validation <- function(snapshot, period, food_root_id, flow_selections, n_clusters, feature_mode) {
  period <- as.character(period %||% "")
  if (!nzchar(period) || !(period %in% analytics_period_choices(snapshot))) {
    return(list(valid = FALSE, reason = "Select a concrete year-month period."))
  }
  purpose_ids <- analytics_food_purpose_ids(snapshot, food_root_id)
  if (!length(purpose_ids)) return(list(valid = FALSE, reason = "Select an active Purpose node for the Food subtree."))
  flows <- analytics_flow_mapping(snapshot, flow_selections)
  if (!isTRUE(flows$valid)) return(list(valid = FALSE, reason = flows$reason))
  cluster_count <- suppressWarnings(as.integer(n_clusters))
  if (length(cluster_count) != 1L || is.na(cluster_count) || cluster_count < 2L) {
    return(list(valid = FALSE, reason = "Select at least two provisional clusters."))
  }
  if (length(feature_mode) != 1L || is.na(feature_mode) || !(feature_mode %in% c("text_merchant", "spending_pattern"))) {
    return(list(valid = FALSE, reason = "Select a supported cluster feature mode."))
  }
  list(valid = TRUE, reason = "", period = period, food_purpose_ids = purpose_ids,
    flow_mapping = flows$mapping, n_clusters = cluster_count, random_state = 42L,
    feature_mode = as.character(feature_mode))
}

dashboard_quality_warnings <- function(snapshot) {
  issues <- snapshot$issues %||% list()
  Filter(function(issue) {
    severity <- issue$severity %||% "warning"
    identical(severity, "warning") || identical(severity, "error")
  }, issues)
}

read_finance_snapshot <- function(workbook_path, python_path = NULL, repo_root = NULL) {
  if (!requireNamespace("reticulate", quietly = TRUE)) {
    stop("The reticulate R package is required")
  }
  if (is.null(repo_root)) {
    stop("The finance repository root is required to initialize Python", call. = FALSE)
  }
  finance_initialize_python(repo_root, python_path)
  workflow <- reticulate::import("finance_workflow")
  snapshot <- workflow$read_snapshot(reticulate::r_to_py(normalizePath(workbook_path, mustWork = TRUE)))

  transactions <- lapply(reticulate::py_to_r(snapshot$transactions), function(transaction) {
    list(
      transaction_id = if (is.null(transaction$transaction_id)) "" else as.character(transaction$transaction_id),
      source_sheet = transaction$source_sheet,
      source_row = transaction$source_row,
      date = as.character(transaction$date %||% ""),
      period = as.character(transaction$period %||% ""),
      description = transaction$description,
      category = transaction$category,
      income = transaction$income,
      expenses = transaction$expenses,
      balance = transaction$balance
    )
  })
  issues <- lapply(reticulate::py_to_r(snapshot$issues), function(issue) {
    list(code = issue$code, message = issue$message, severity = issue$severity,
      sheet = issue$sheet, coordinate = issue$coordinate)
  })
  taxonomy_nodes <- lapply(reticulate::py_to_r(snapshot$taxonomy_nodes), function(node) list(
    label_id = as.character(node$label_id), dimension = as.character(node$dimension),
    display_name = as.character(node$display_name), parent_id = if (is.null(node$parent_id)) NULL else as.character(node$parent_id), active = isTRUE(node$active)))
  merchants <- lapply(reticulate::py_to_r(snapshot$merchants), function(merchant) list(
    merchant_id = as.character(merchant$merchant_id), display_name = as.character(merchant$display_name), active = isTRUE(merchant$active)))
  merchant_aliases <- lapply(reticulate::py_to_r(snapshot$merchant_aliases), function(alias) list(
    alias_id = as.character(alias$alias_id), merchant_id = as.character(alias$merchant_id),
    normalized_pattern = as.character(alias$normalized_pattern), match_type = as.character(alias$match_type), active = isTRUE(alias$active)))
  transaction_labels <- lapply(reticulate::py_to_r(snapshot$transaction_labels), function(label) list(
    transaction_id = as.character(label$transaction_id), dimension = as.character(label$dimension),
    label_id = as.character(label$label_id), assignment_method = as.character(label$assignment_method), review_status = as.character(label$review_status)))
  taxonomy_module <- reticulate::import("finance_workflow.taxonomy")
  taxonomy_version <- as.character(taxonomy_module$taxonomy_fingerprint(snapshot$taxonomy_nodes, snapshot$merchant_aliases))

  list(transactions = transactions, taxonomy_nodes = taxonomy_nodes, merchants = merchants,
    merchant_aliases = merchant_aliases, transaction_labels = transaction_labels, issues = issues,
    fingerprint = snapshot$fingerprint_sha256,
    taxonomy_fingerprint = taxonomy_version,
    category_choices = reticulate::py_to_r(snapshot$category_choices))
}
