.bridge_candidates <- c(
  file.path("R", "modules", "python_bridge.R"),
  file.path("..", "..", "modules", "python_bridge.R")
)
.bridge_file <- .bridge_candidates[file.exists(.bridge_candidates)]
if (!length(.bridge_file)) stop("python_bridge.R not found")
source(.bridge_file[[1]])
source(file.path(dirname(.bridge_file[[1]]), "import_review.R"))

test_that("python bridge finds the repository from the app path with spaces", {
  repo <- tempfile("finance repo with spaces ")
  dir.create(file.path(repo, "R"), recursive = TRUE)
  dir.create(file.path(repo, "finance_workflow"))
  app_file <- file.path(repo, "R", "app.R")
  file.create(app_file)

  expect_equal(
    normalizePath(finance_repo_root(app_file), winslash = "/"),
    normalizePath(repo, winslash = "/")
  )
})

test_that("python path selects platform venvs and honors an explicit override", {
  repo <- tempfile("finance repo with spaces ")
  windows_python <- file.path(repo, ".venv", "Scripts", "python.exe")
  posix_python <- file.path(repo, ".venv", "bin", "python")
  override_python <- file.path(repo, "custom python", "python")
  dir.create(dirname(windows_python), recursive = TRUE)
  dir.create(dirname(posix_python), recursive = TRUE)
  dir.create(dirname(override_python), recursive = TRUE)
  file.create(windows_python, posix_python, override_python)

  expect_equal(
    finance_python_path(repo, os_type = "windows", override = ""),
    normalizePath(windows_python, winslash = "/")
  )
  expect_equal(
    finance_python_path(repo, os_type = "unix", override = ""),
    normalizePath(posix_python, winslash = "/")
  )
  expect_equal(
    finance_python_path(repo, os_type = "unix", override = override_python),
    override_python
  )
  empty_repo <- tempfile("empty finance repo ")
  dir.create(empty_repo)
  expect_error(
    finance_python_path(empty_repo, os_type = "unix", override = ""),
    "Python environment not found"
  )
})


test_that("every R decision is converted and passed to the Python resolver", {
  decisions <- list(
    list(transaction_id = "tx-a", proposal_index = 1L, flow_id = "flow-expense",
      purpose_leaf_id = "purpose-food", tag_ids = c("tag-one", "tag-two"),
      merchant_id = "merchant-a", owner_approved = TRUE, duplicate_decision = "import"),
    list(transaction_id = "tx-b", proposal_index = 2L, flow_id = NULL,
      purpose_leaf_id = NULL, tag_ids = character(), merchant_id = NULL,
      owner_approved = FALSE, duplicate_decision = "skip")
  )
  constructed <- list()
  captured <- NULL
  factory <- function(...) {
    constructed[[length(constructed) + 1L]] <<- list(...)
    constructed[[length(constructed)]]
  }
  resolver <- function(preview, python_decisions) {
    captured <<- list(preview = preview, decisions = python_decisions)
    "resolved-preview"
  }

  result <- resolve_import_decisions_with(list(id = "python-preview"), decisions, factory, resolver)
  expect_equal(result, "resolved-preview")
  expect_equal(captured$preview$id, "python-preview")
  expect_length(captured$decisions, 2)
  expect_equal(vapply(constructed, `[[`, integer(1), "proposal_index"), c(0L, 1L))
  expect_equal(unlist(constructed[[1]]$tag_ids), c("tag-one", "tag-two"))
  expect_true(constructed[[1]]$owner_approved)
  expect_equal(constructed[[2]]$duplicate_decision, "skip")
})
