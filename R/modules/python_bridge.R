plain_classification_snapshot <- function(snapshot) {
  stopifnot(is.list(snapshot))
  taxonomy <- lapply(snapshot$taxonomy_nodes %||% snapshot$taxonomy %||% list(), function(node) list(
    label_id = as.character(node$label_id %||% ""),
    dimension = as.character(node$dimension %||% ""),
    display_name = as.character(node$display_name %||% ""),
    parent_id = if (is.null(node$parent_id)) NULL else as.character(node$parent_id),
    active = isTRUE(node$active)
  ))
  merchants <- lapply(snapshot$merchants %||% list(), function(merchant) list(
    merchant_id = as.character(merchant$merchant_id %||% ""),
    display_name = as.character(merchant$display_name %||% ""),
    active = isTRUE(merchant$active)
  ))
  merchant_aliases <- lapply(snapshot$merchant_aliases %||% list(), function(alias) list(
    alias_id = as.character(alias$alias_id %||% ""),
    merchant_id = as.character(alias$merchant_id %||% ""),
    normalized_pattern = as.character(alias$normalized_pattern %||% ""),
    match_type = as.character(alias$match_type %||% ""),
    active = isTRUE(alias$active)
  ))
  transaction_labels <- lapply(snapshot$transaction_labels %||% list(), function(label) list(
    transaction_id = as.character(label$transaction_id %||% ""),
    dimension = as.character(label$dimension %||% ""),
    label_id = as.character(label$label_id %||% ""),
    assignment_method = as.character(label$assignment_method %||% ""),
    review_status = as.character(label$review_status %||% "pending")
  ))
  list(taxonomy = taxonomy, merchants = merchants, merchant_aliases = merchant_aliases, transaction_labels = transaction_labels)
}

resolve_repo_path <- function(path, repo_root) {
  if (is.null(path) || length(path) != 1L || is.na(path)) return("")
  path <- trimws(path)
  if (!nzchar(path)) return(path)
  path <- path.expand(path)
  is_absolute <- grepl("^(/|[A-Za-z]:[/\\\\]|\\\\\\\\)", path, perl = TRUE)
  if (is_absolute) path else file.path(repo_root, path)
}

finance_repo_root <- function(app_file) {
  if (is.null(app_file) || length(app_file) != 1 || !nzchar(app_file)) {
    stop("A path to R/app.R is required to locate the finance repository", call. = FALSE)
  }

  candidate <- normalizePath(path.expand(app_file), winslash = "/", mustWork = FALSE)
  if (!dir.exists(candidate)) candidate <- dirname(candidate)

  repeat {
    if (file.exists(file.path(candidate, "R", "app.R")) &&
        dir.exists(file.path(candidate, "finance_workflow"))) {
      return(normalizePath(candidate, winslash = "/", mustWork = TRUE))
    }
    parent <- dirname(candidate)
    if (identical(parent, candidate)) break
    candidate <- parent
  }

  stop(
    sprintf("Could not find the finance repository above app path: %s", app_file),
    call. = FALSE
  )
}

finance_python_path <- function(
  repo_root,
  os_type = .Platform$OS.type,
  override = Sys.getenv("RETICULATE_PYTHON")
) {
  repo_root <- normalizePath(path.expand(repo_root), winslash = "/", mustWork = TRUE)
  if (!is.null(override) && length(override) == 1 && nzchar(trimws(override))) {
    selected <- path.expand(trimws(override))
    is_absolute <- grepl("^(/|[A-Za-z]:[/\\\\]|\\\\\\\\)", selected, perl = TRUE)
    if (!is_absolute) selected <- file.path(repo_root, selected)
    if (!file.exists(selected)) {
      stop(sprintf("RETICULATE_PYTHON override does not exist: %s", override), call. = FALSE)
    }
    return(selected)
  }

  executable <- if (identical(tolower(os_type), "windows")) {
    file.path(".venv", "Scripts", "python.exe")
  } else if (identical(tolower(os_type), "unix")) {
    file.path(".venv", "bin", "python")
  } else {
    stop(sprintf("Unsupported operating system type for Python: %s", os_type), call. = FALSE)
  }

  selected <- file.path(repo_root, executable)
  if (!file.exists(selected)) {
    stop(
      sprintf(
        "Python environment not found at %s; create the repository .venv or set RETICULATE_PYTHON.",
        selected
      ),
      call. = FALSE
    )
  }
  selected
}

finance_initialize_python <- function(repo_root, python_path = NULL) {
  if (!requireNamespace("reticulate", quietly = TRUE)) {
    stop("The reticulate R package is required to use the finance Python workflow", call. = FALSE)
  }

  selected_python <- if (!is.null(python_path) && nzchar(python_path)) {
    finance_python_path(repo_root, override = python_path)
  } else {
    finance_python_path(repo_root)
  }
  root <- normalizePath(repo_root, winslash = "/", mustWork = TRUE)

  reticulate::use_python(selected_python, required = TRUE)
  reticulate::py_run_string("import sys")
  current_paths <- reticulate::py_to_r(reticulate::py_eval("sys.path"))
  if (!(root %in% current_paths)) {
    python_root <- encodeString(root, quote = "\"")
    reticulate::py_run_string(sprintf("import sys; sys.path.insert(0, %s)", python_root))
  }

  invisible(selected_python)
}

analytics_python_field <- function(value, name, default = NULL) {
  field <- if (is.list(value) && name %in% names(value)) {
    value[[name]]
  } else if (requireNamespace("reticulate", quietly = TRUE) && reticulate::is_py_object(value)) {
    reticulate::py_get_attr(value, name)
  } else {
    default
  }
  if (is.null(field)) return(default)
  if (requireNamespace("reticulate", quietly = TRUE) && reticulate::is_py_object(field)) {
    field <- reticulate::py_to_r(field)
  }
  if (is.null(field)) default else field
}

analytics_scalar_number <- function(value, default = NA_real_) {
  converted <- suppressWarnings(as.numeric(value))
  if (length(converted) != 1L || is.na(converted)) default else converted
}

analytics_scalar_integer <- function(value, default = 0L) {
  converted <- suppressWarnings(as.integer(value))
  if (length(converted) != 1L || is.na(converted)) default else converted
}

analytics_plain_descriptors <- function(value) {
  if (is.null(value)) return(list())
  if (requireNamespace("reticulate", quietly = TRUE) && reticulate::is_py_object(value)) {
    value <- reticulate::py_to_r(value)
  }
  lapply(value, function(item) list(
    provisional_cluster_id = as.character(analytics_python_field(item, "provisional_cluster_id", "")),
    member_count = analytics_scalar_integer(analytics_python_field(item, "member_count", 0L)),
    aggregate_mean = analytics_scalar_number(analytics_python_field(item, "aggregate_mean", NA_real_))
  ))
}

analytics_plain_food_share_report <- function(report) {
  list(
    period = as.character(analytics_python_field(report, "period", "")),
    gross_purchase_amount = analytics_scalar_number(analytics_python_field(report, "gross_purchase_amount", 0), 0),
    gross_purchase_count = analytics_scalar_integer(analytics_python_field(report, "gross_purchase_count", 0L)),
    food_numerator_amount = analytics_scalar_number(analytics_python_field(report, "food_numerator_amount", 0), 0),
    food_numerator_count = analytics_scalar_integer(analytics_python_field(report, "food_numerator_count", 0L)),
    gross_amount_share = analytics_scalar_number(analytics_python_field(report, "gross_amount_share", NA_real_)),
    gross_count_share = analytics_scalar_number(analytics_python_field(report, "gross_count_share", NA_real_)),
    classified_only_amount_share = analytics_scalar_number(analytics_python_field(report, "classified_only_amount_share", NA_real_)),
    purpose_coverage_amount = analytics_scalar_number(analytics_python_field(report, "purpose_coverage_amount", 0), 0),
    purpose_coverage_count = analytics_scalar_number(analytics_python_field(report, "purpose_coverage_count", 0), 0),
    excluded_income_amount = analytics_scalar_number(analytics_python_field(report, "excluded_income_amount", 0), 0),
    excluded_transfer_amount = analytics_scalar_number(analytics_python_field(report, "excluded_transfer_amount", 0), 0),
    excluded_refund_amount = analytics_scalar_number(analytics_python_field(report, "excluded_refund_amount", 0), 0),
    suppressed_reason = as.character(analytics_python_field(report, "suppressed_reason", ""))
  )
}

analytics_plain_cluster_report <- function(report, source_fingerprint = NULL) {
  fingerprint <- analytics_python_field(report, "source_fingerprint", source_fingerprint %||% "")
  list(
    period = as.character(analytics_python_field(report, "period", "")),
    chosen_cluster_count = analytics_scalar_integer(analytics_python_field(report, "chosen_cluster_count", 0L)),
    random_state = analytics_scalar_integer(analytics_python_field(report, "random_state", 42L), 42L),
    feature_mode = as.character(analytics_python_field(report, "feature_mode", "text_merchant")),
    provisional = isTRUE(analytics_python_field(report, "provisional", TRUE)),
    quality = analytics_scalar_number(analytics_python_field(report, "quality", NA_real_)),
    stability = analytics_scalar_number(analytics_python_field(report, "stability", NA_real_)),
    suppressed_reason = as.character(analytics_python_field(report, "suppressed_reason", "")),
    aggregate_descriptors = analytics_plain_descriptors(analytics_python_field(report, "aggregate_descriptors", list())),
    source_fingerprint = as.character(fingerprint %||% "")
  )
}

analytics_food_share_from_snapshot <- function(snapshot, period, food_purpose_ids, flow_mapping, builder) {
  if (!is.function(builder) && !(requireNamespace("reticulate", quietly = TRUE) && reticulate::is_py_object(builder))) {
    stop("A Python Food-share builder is required", call. = FALSE)
  }
  raw <- builder(snapshot, period = period,
    food_purpose_ids = as.list(unique(as.character(food_purpose_ids))),
    flow_mapping = as.list(flow_mapping))
  analytics_plain_food_share_report(raw)
}

analytics_cluster_report_from_snapshot <- function(snapshot, period, n_clusters, random_state = 42L,
    feature_mode = "text_merchant", source_fingerprint = "", builder) {
  if (!is.function(builder) && !(requireNamespace("reticulate", quietly = TRUE) && reticulate::is_py_object(builder))) {
    stop("A Python cluster builder is required", call. = FALSE)
  }
  raw <- builder(snapshot, period = period, n_clusters = as.integer(n_clusters),
    random_state = as.integer(random_state), feature_mode = feature_mode)
  analytics_plain_cluster_report(raw, source_fingerprint)
}

analytics_cluster_members_from_python <- function(members) {
  if (requireNamespace("reticulate", quietly = TRUE) && reticulate::is_py_object(members)) {
    members <- reticulate::py_to_r(members)
  }
  rows <- lapply(members, function(member) {
    date <- analytics_python_field(member, "date", "")
    if (inherits(date, "Date") || inherits(date, "POSIXt")) date <- as.character(date)
    data.frame(
      date = as.character(date %||% ""),
      description = as.character(analytics_python_field(member, "description", "")),
      income = analytics_scalar_number(analytics_python_field(member, "income", NA_real_)),
      expenses = analytics_scalar_number(analytics_python_field(member, "expenses", NA_real_)),
      stringsAsFactors = FALSE
    )
  })
  if (!length(rows)) return(data.frame(date = character(), description = character(), income = numeric(), expenses = numeric()))
  do.call(rbind, rows)
}

finance_analytics_context <- function(workbook_path, python_path = NULL, repo_root = NULL) {
  if (is.null(repo_root)) stop("The finance repository root is required to initialize Python", call. = FALSE)
  finance_initialize_python(repo_root, python_path)
  workflow <- reticulate::import("finance_workflow", convert = FALSE)
  analytics <- reticulate::import("finance_workflow.analytics", convert = FALSE)
  snapshot <- workflow$read_snapshot(reticulate::r_to_py(normalizePath(workbook_path, mustWork = TRUE)))
  list(snapshot = snapshot, analytics = analytics)
}

python_food_share_report <- function(workbook_path, period, food_purpose_ids, flow_mapping,
    python_path = NULL, repo_root = NULL) {
  context <- finance_analytics_context(workbook_path, python_path, repo_root)
  report <- analytics_food_share_from_snapshot(context$snapshot, period, food_purpose_ids, flow_mapping,
    context$analytics$build_food_share)
  report$source_fingerprint <- as.character(reticulate::py_to_r(context$snapshot$fingerprint_sha256))
  report
}

python_cluster_report <- function(workbook_path, period, n_clusters, feature_mode = "text_merchant",
    random_state = 42L, python_path = NULL, repo_root = NULL) {
  context <- finance_analytics_context(workbook_path, python_path, repo_root)
  fingerprint <- as.character(reticulate::py_to_r(context$snapshot$fingerprint_sha256))
  analytics_cluster_report_from_snapshot(context$snapshot, period, n_clusters, random_state,
    feature_mode, fingerprint, context$analytics$discover_clusters)
}

python_cluster_members <- function(workbook_path, period, n_clusters, feature_mode, cluster_id,
    expected_source_fingerprint, random_state = 42L, python_path = NULL, repo_root = NULL) {
  context <- finance_analytics_context(workbook_path, python_path, repo_root)
  fingerprint <- as.character(reticulate::py_to_r(context$snapshot$fingerprint_sha256))
  if (!nzchar(expected_source_fingerprint) || !identical(fingerprint, expected_source_fingerprint)) {
    stop("The workbook changed after cluster analysis; rerun analytics before drilling down.", call. = FALSE)
  }
  report <- context$analytics$discover_clusters(context$snapshot, period = period,
    n_clusters = as.integer(n_clusters), random_state = as.integer(random_state), feature_mode = feature_mode)
  members <- context$analytics$cluster_members(context$snapshot, report, cluster_id)
  analytics_cluster_members_from_python(members)
}
