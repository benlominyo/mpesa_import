.bridge_candidates <- c(
  file.path("R", "modules", "python_bridge.R"),
  file.path("..", "..", "modules", "python_bridge.R")
)
.bridge_file <- .bridge_candidates[file.exists(.bridge_candidates)]
if (!length(.bridge_file)) stop("python_bridge.R not found")
source(.bridge_file[[1]])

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


test_that("typed relative paths resolve from the repo root", {
  expect_equal(resolve_repo_path("data/workbooks/finance.xlsx", "/repo"), "/repo/data/workbooks/finance.xlsx")
  expect_equal(resolve_repo_path("/abs/finance.xlsx", "/repo"), "/abs/finance.xlsx")
  expect_equal(resolve_repo_path("", "/repo"), "")
})

