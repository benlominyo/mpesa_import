.bridge_candidates <- c(
  file.path("R", "modules", "python_bridge.R"),
  file.path("..", "..", "modules", "python_bridge.R")
)
.bridge_file <- .bridge_candidates[file.exists(.bridge_candidates)]
if (!length(.bridge_file)) stop("python_bridge.R not found")
source(.bridge_file[[1]])
source(file.path(dirname(.bridge_file[[1]]), "import_review.R"))
source(file.path(dirname(.bridge_file[[1]]), "editor.R"))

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

test_that("typed relative paths resolve from the repo root", {
  expect_equal(resolve_repo_path("data/workbooks/finance.xlsx", "/repo"), "/repo/data/workbooks/finance.xlsx")
  expect_equal(resolve_repo_path("/abs/finance.xlsx", "/repo"), "/abs/finance.xlsx")
  expect_equal(resolve_repo_path("", "/repo"), "")
})

test_that("python edit bridge previews a February edit on the synthetic fixture", {
  skip_if_not(nzchar(Sys.getenv("RETICULATE_PYTHON")), "RETICULATE_PYTHON is not set")
  skip_if_not_installed("reticulate")
  repo <- normalizePath(file.path("..", "..", ".."), winslash = "/", mustWork = TRUE)
  finance_initialize_python(repo, NULL)
  fixtures <- reticulate::import("tests.fixtures.workbooks")
  workbook <- tempfile(fileext = ".xlsx")
  pathlib <- reticulate::import("pathlib")
  fixtures$create_supported_workbook(pathlib$Path(workbook))

  preview <- python_preview_edits(workbook,
    list(list(source_sheet = "February", source_row = 4L, changes = list(Description = "Synthetic edit"))),
    NULL, repo)

  expect_true(preview$preview_ready)
  expect_equal(preview$row_proposals[[1]]$destination_sheet, "February")
})

test_that("bridge maps a row suggestion separately from the decision", {
  skip_if_not(nzchar(Sys.getenv("RETICULATE_PYTHON")), "RETICULATE_PYTHON is not set")
  skip_if_not_installed("reticulate")
  repo <- normalizePath(file.path("..", "..", ".."), winslash = "/", mustWork = TRUE)
  finance_initialize_python(repo, NULL)
  models <- reticulate::import("finance_workflow.models")
  suggestion <- models$ClassificationSuggestion(
    purpose_leaf_id = "purpose_test", flow_id = NULL, tag_ids = reticulate::tuple(),
    merchant_id = NULL, assignment_method = "model", confidence = 0.8,
    rationale = "Synthetic model hint")
  proposal <- models$RowProposal("January", 0L, suggestion = suggestion, classification = NULL)

  r <- python_row_proposal_to_r(proposal)

  expect_equal(r$suggestion$purpose_leaf_id, "purpose_test")
  expect_equal(r$suggestion$assignment_method, "model")
  expect_null(r$classification)
  expect_null(r$abstention_reason)

  abstained <- python_row_proposal_to_r(models$RowProposal("January", 0L, abstention_reason = "No evidence"))
  expect_null(abstained$suggestion)
  expect_equal(abstained$abstention_reason, "No evidence")
})
