# Matte black theme for the dashboard. Colors and fonts come from the web app's
# own tokens.css and fonts.css, so the R dashboard and the browser app match.

matte_head <- function(repo_root) {
  shiny::addResourcePath("matte-web", file.path(repo_root, "web", "src", "styles"))
  # fonts.css loads "/fonts/...", so the bundled fonts are served at /fonts.
  shiny::addResourcePath("fonts", file.path(repo_root, "web", "public", "fonts"))
  shiny::addResourcePath("matte-r", file.path(repo_root, "R", "www"))
  shiny::tags$head(
    shiny::tags$meta(name = "color-scheme", content = "dark"),
    shiny::tags$link(rel = "stylesheet", href = "matte-web/tokens.css"),
    shiny::tags$link(rel = "stylesheet", href = "matte-web/fonts.css"),
    shiny::tags$link(rel = "stylesheet", href = "matte-r/matte.css")
  )
}
