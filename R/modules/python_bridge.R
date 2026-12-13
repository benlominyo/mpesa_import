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
