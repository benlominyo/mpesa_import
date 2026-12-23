import "./styles/fonts.css";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/components.css";
import "./styles/shell.css";
import "./styles/motion.css";
import { apiClient } from "./api/client";
import { createAnalyticsPage } from "./features/analytics/analytics_page";
import { createImportPage } from "./features/import/import_page";
import { createLedgerPage } from "./features/ledger/ledger_page";
import { createOrganizePage } from "./features/organize/organize_page";
import { createStartPage } from "./features/start/start_page";
import { createAppShell } from "./shell/app_shell";
import { lazyPage, type PageDef } from "./shell/nav";
import { appStore } from "./state/app_state";

// The shell's refresh exists only after the shell is built; the start page calls through this.
let refreshWorkbook: () => Promise<void> = async () => undefined;

const pages: PageDef[] = [
  lazyPage("start", "Get started", "start", "start", () => createStartPage({ client: apiClient, refresh: () => refreshWorkbook() })),
  lazyPage("import", "Import", "work", "import", createImportPage),
  lazyPage("organize", "Organize", "work", "organize", createOrganizePage),
  lazyPage("ledger", "Ledger", "work", "ledger", createLedgerPage),
  lazyPage("analytics", "Analytics", "insight", "analytics", () => createAnalyticsPage()),
];

const root = document.getElementById("app");
if (root) refreshWorkbook = createAppShell(root, pages, { client: apiClient, store: appStore }).refresh;
