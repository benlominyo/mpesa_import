.theme_module <- if (file.exists(file.path("R", "modules", "theme.R"))) file.path("R", "modules", "theme.R") else file.path("..", "..", "modules", "theme.R")
source(.theme_module)
.theme_repo <- normalizePath(file.path(dirname(.theme_module), "..", ".."), winslash = "/")

test_that("the dashboard head links the web tokens, fonts and the matte stylesheet", {
  html <- htmltools::renderTags(matte_head(.theme_repo))$head

  expect_match(html, 'href="matte-web/tokens.css"', fixed = TRUE)
  expect_match(html, 'href="matte-web/fonts.css"', fixed = TRUE)
  expect_match(html, 'href="matte-r/matte.css"', fixed = TRUE)
  expect_match(html, 'name="color-scheme" content="dark"', fixed = TRUE)
})

test_that("theme resource folders serve the files the stylesheets reference", {
  matte_head(.theme_repo)
  paths <- shiny::resourcePaths()

  expect_true(file.exists(file.path(paths[["matte-web"]], "tokens.css")))
  expect_true(file.exists(file.path(paths[["fonts"]], "inter-latin-wght.woff2")))
  expect_true(file.exists(file.path(paths[["matte-r"]], "matte.css")))
})

test_that("matte.css takes every color from the shared tokens", {
  css <- paste(readLines(file.path(.theme_repo, "R", "www", "matte.css"), warn = FALSE), collapse = "\n")

  expect_false(grepl("#[0-9a-fA-F]{3,8}\\b", css))
  expect_false(grepl("rgb\\(", css))
  expect_match(css, "var(--bg)", fixed = TRUE)
})
