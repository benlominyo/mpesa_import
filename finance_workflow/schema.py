"""Read-only workbook schema inspection."""

from __future__ import annotations

from calendar import month_name
from datetime import date, datetime
import re
from pathlib import Path
from typing import Iterable

from openpyxl import load_workbook

from .models import ValidationIssue, WorkbookSchema
from .taxonomy import Merchant, MerchantAlias, TaxonomyNode, TransactionLabel, validate_taxonomy


REQUIRED_COLUMNS = ("Month", "Date", "Description", "Category", "Income", "Expenses", "Balance")


DATE_HEADER_ALIASES = ("Date", "Date (MM,DD,YY)")
LEGACY_MONTHS = tuple(month_name[i] for i in range(1, 13))


def _normalized(value: object | None) -> str:
    return str(value).strip().lower() if value is not None else ""


def _find_header(sheet) -> tuple[int, dict[str, int]] | None:
    for row in sheet.iter_rows():
        columns: dict[str, int] = {}
        for cell in row:
            normalized = _normalized(cell.value)
            if normalized:
                for name in REQUIRED_COLUMNS:
                    if normalized == name.lower():
                        columns[name] = cell.column
                    elif name == "Date" and normalized == "date (mm,dd,yy)":
                        columns[name] = cell.column
        if set(columns) == set(REQUIRED_COLUMNS):
            return row[0].row, columns
    return None


def _read_formula_category_choices(workbook, formula: str) -> tuple[str, ...]:
    """Read a category validation list from a workbook sheet/range."""
    if "!" not in formula:
        return ()
    sheet_name, range_text = formula.split("!", 1)
    sheet_name = sheet_name.strip("'\"$")
    if sheet_name not in workbook.sheetnames:
        return ()

    sheet = workbook[sheet_name]
    range_text = range_text.strip("$").replace("$", "")
    try:
        start, end = range_text.split(":", 1)
        cells = sheet[start:end]
    except Exception:
        return ()

    values: list[str] = []
    for row in cells:
        for cell in row:
            if isinstance(cell.value, str) and cell.value.strip():
                values.append(cell.value.strip())
    return tuple(dict.fromkeys(values))


def period_for_transaction(sheet_name: str, date_value: date | datetime | str | None) -> str | None:
    """Return a validated YYYY-MM period for a supported ledger sheet."""
    sheet_name = sheet_name.strip()
    explicit = re.fullmatch(r"(\d{4})-(\d{2})", sheet_name)
    if explicit:
        year, month = explicit.groups()
        parsed_period = f"{year}-{month}"
        try:
            year_i, month_i = int(year), int(month)
            date(year_i, month_i, 1)
        except (TypeError, ValueError):
            return None

        if date_value is None:
            return parsed_period
        if isinstance(date_value, datetime):
            actual = date_value.date()
        elif isinstance(date_value, date):
            actual = date_value
        elif isinstance(date_value, str):
            text = date_value.strip()
            actual = None
            for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%d/%m/%Y"):
                try:
                    actual = datetime.strptime(text, fmt).date()
                    break
                except ValueError:
                    continue
            if actual is None:
                return None
        else:
            return None
        if actual.year != year_i or actual.month != month_i:
            return None
        return parsed_period

    year_month_name = re.fullmatch(r"(\d{4})[- ]([A-Za-z]+)", sheet_name)
    if year_month_name:
        year_text, month_text = year_month_name.groups()
        month_lookup = {
            name[:3].casefold(): i
            for i, name in enumerate(month_name if False else ("", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"))
            if i
        }
        month_lookup.update({name.casefold(): i for i, name in enumerate(("", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")) if i})
        sheet_month = month_lookup.get(month_text.casefold())
        if sheet_month is None:
            return None
        year_i = int(year_text)
        if date_value is None:
            return f"{year_i}-{sheet_month:02d}"
        if isinstance(date_value, datetime):
            actual = date_value.date()
        elif isinstance(date_value, date):
            actual = date_value
        elif isinstance(date_value, str):
            actual = None
            for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%d/%m/%Y"):
                try:
                    actual = datetime.strptime(date_value.strip(), fmt).date()
                    break
                except ValueError:
                    continue
            if actual is None:
                return None
        else:
            return None
        if actual.year != year_i or actual.month != sheet_month:
            return None
        return f"{year_i}-{sheet_month:02d}"

    legacy_lookup = {name.casefold(): i for i, name in enumerate(("", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")) if i}
    legacy_lookup.update({name[:3].casefold(): i for i, name in enumerate(("", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")) if i})
    sheet_month = legacy_lookup.get(sheet_name.casefold())
    if sheet_month is None:
        return None

    if date_value is None:
        return None
    if isinstance(date_value, datetime):
        actual = date_value.date()
    elif isinstance(date_value, date):
        actual = date_value
    elif isinstance(date_value, str):
        actual = None
        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%d/%m/%Y"):
            try:
                actual = datetime.strptime(date_value.strip(), fmt).date()
                break
            except ValueError:
                continue
        if actual is None:
            return None
    else:
        return None
    if actual.month != sheet_month:
        return None
    return f"{actual.year}-{sheet_month:02d}"


def _header_key(value: object | None) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")


def _sheet_records(workbook, sheet_name: str) -> tuple[dict[str, object], ...]:
    if sheet_name not in workbook.sheetnames:
        return ()
    sheet = workbook[sheet_name]
    header_row_number: int | None = None
    header_row: dict[int, str] = {}
    for row in sheet.iter_rows(min_row=1, max_row=sheet.max_row):
        candidate = {cell.column: _header_key(cell.value) for cell in row if _header_key(cell.value)}
        if len(candidate) >= 2:
            header_row_number = row[0].row
            header_row = candidate
            break
    if header_row_number is None:
        return ()
    records: list[dict[str, object]] = []
    for row_number in range(header_row_number + 1, sheet.max_row + 1):
        record = {key: sheet.cell(row_number, column).value for column, key in header_row.items()}
        if any(value not in (None, "") for value in record.values()):
            records.append(record)
    return tuple(records)


def _active(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value or "").strip().lower() in ("true", "yes", "1", "active")


def inspect_schema(path: Path) -> WorkbookSchema:
    """Inspect a workbook without changing it or requiring a real ledger."""
    path = Path(path)
    issues: list[ValidationIssue] = []

    if not path.exists():
        issues.append(ValidationIssue("missing_workbook", f"Workbook not found: {path}"))
        return WorkbookSchema(path=str(path), issues=tuple(issues))

    try:
        workbook = load_workbook(path, data_only=False)
    except Exception as exc:
        issues.append(ValidationIssue("unreadable_workbook", f"Could not read workbook: {exc}"))
        return WorkbookSchema(path=str(path), issues=tuple(issues))

    month_sheets: list[str] = []
    header_rows: dict[str, int] = {}
    required_columns: dict[str, int] = {}
    formula_cells: list[str] = []
    validation_sources: list[str] = []
    category_choices: list[str] = []
    table_ranges: dict[str, str] = {}
    supported_features: set[str] = set()

    for sheet in workbook.worksheets:
        header = _find_header(sheet)
        if header is None:
            continue

        header_row, columns = header
        month_sheets.append(sheet.title)
        header_rows[sheet.title] = header_row
        if not required_columns:
            required_columns = dict(columns)
        elif set(required_columns) != set(columns):
            issues.append(
                ValidationIssue(
                    "ambiguous_ledger_columns",
                    f"Required columns differ in sheet {sheet.title}",
                    sheet=sheet.title,
                )
            )

        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    formula_cells.append(f"{sheet.title}!{cell.coordinate}")

        if sheet.conditional_formatting:
            supported_features.add("conditional_formatting")
        if sheet.tables:
            supported_features.add("tables")
            for table in sheet.tables.values():
                table_ranges[sheet.title] = table.ref

        if sheet.iter_rows():
            for row in sheet.iter_rows():
                for cell in row:
                    if cell.has_style:
                        supported_features.add("styles")
                        break
                if "styles" in supported_features:
                    break

        for validation in sheet.data_validations.dataValidation:
            if validation.type == "list" and validation.formula1:
                source = validation.formula1
                validation_sources.append(source)
                choices = _read_formula_category_choices(workbook, source)
                category_choices.extend(choices)
                supported_features.add("category_validation")

        if any(isinstance(value, str) and value.startswith("=") for row in sheet.iter_rows() for value in (cell.value for cell in row)):
            supported_features.add("formulas")

    if not month_sheets:
        issues.append(
            ValidationIssue(
                "unknown_ledger_schema",
                "No worksheet contains the required ledger column header",
            )
        )

    taxonomy_issues: list[ValidationIssue] = []
    merchant_records = ()
    alias_records = ()
    transaction_label_records = ()
    node_records = ()

    nodes: list[TaxonomyNode] = []
    merchants: list[Merchant] = []
    aliases: list[MerchantAlias] = []
    transaction_labels: list[TransactionLabel] = []

    for record in merchant_records:
        if not isinstance(record.get("Name"), str) or not record["Name"].strip():
            taxonomy_issues.append(ValidationIssue("invalid_merchant", f"Merchant record is missing a valid name: {record}"))
            continue
        merchant = Merchant(
            name=record["Name"].strip(),
            active=_active(record.get("Active")),
            notes=record.get("Notes"),
        )
        merchants.append(merchant)

    for record in alias_records:
        if not isinstance(record.get("Alias"), str) or not record["Alias"].strip():
            taxonomy_issues.append(ValidationIssue("invalid_alias", f"Alias record is missing a valid alias: {record}"))
            continue
        alias = MerchantAlias(
            alias=record["Alias"].strip(),
            active=_active(record.get("Active")),
            notes=record.get("Notes"),
        )
        aliases.append(alias)

    for record in transaction_label_records:
        if not isinstance(record.get("Label"), str) or not record["Label"].strip():
            taxonomy_issues.append(ValidationIssue("invalid_transaction_label", f"Transaction label record is missing a valid label: {record}"))
            continue
        transaction_label = TransactionLabel(
            label=record["Label"].strip(),
            active=_active(record.get("Active")),
            notes=record.get("Notes"),
        )
        transaction_labels.append(transaction_label)

    for record in node_records:
        if not isinstance(record.get("Node"), str) or not record["Node"].strip():
            taxonomy_issues.append(ValidationIssue("invalid_taxonomy_node", f"Taxonomy node record is missing a valid node: {record}"))
            continue
        node = TaxonomyNode(
            node=record["Node"].strip(),
            parent=record.get("Parent") and record["Parent"].strip(),
            active=_active(record.get("Active")),
            notes=record.get("Notes"),
        )
        nodes.append(node)

    if taxonomy_issues:
        issues.extend(taxonomy_issues)
    else:
        validate_taxonomy(merchants, aliases, transaction_labels, nodes, issues)

    for record in _sheet_records(workbook, "Taxonomy"):
        label_id = str(record.get("label_id") or "").strip()
        dimension = str(record.get("dimension") or "").strip().lower()
        display_name = str(record.get("display_name") or "").strip()
        parent_id = str(record.get("parent_id") or "").strip() or None
        if label_id:
            nodes.append(TaxonomyNode(label_id, dimension, display_name, parent_id, _active(record.get("active", True))))

    for record in _sheet_records(workbook, "Taxonomy Nodes"):
        label_id = str(record.get("node") or record.get("label_id") or "").strip()
        dimension = str(record.get("dimension") or "purpose").strip().lower()
        display_name = str(record.get("display_name") or label_id).strip()
        parent_id = str(record.get("parent") or record.get("parent_id") or "").strip() or None
        if label_id:
            nodes.append(TaxonomyNode(label_id, dimension, display_name, parent_id, _active(record.get("active", True))))

    for record in _sheet_records(workbook, "Merchants"):
        merchant_id = str(record.get("merchant_id") or record.get("name") or "").strip()
        display_name = str(record.get("display_name") or record.get("name") or "").strip()
        if merchant_id:
            merchants.append(Merchant(merchant_id, display_name or merchant_id, _active(record.get("active", True))))

    for record in _sheet_records(workbook, "Merchant Aliases"):
        alias_id = str(record.get("alias_id") or record.get("alias") or "").strip()
        merchant_id = str(record.get("merchant_id") or "").strip()
        pattern = str(record.get("normalized_pattern") or record.get("alias") or "").strip()
        match_type = str(record.get("match_type") or "exact").strip().lower()
        if alias_id:
            aliases.append(MerchantAlias(alias_id, merchant_id, pattern, match_type, _active(record.get("active", True))))

    for record in _sheet_records(workbook, "Transaction Labels"):
        transaction_id = str(record.get("transaction_id") or "").strip()
        dimension = str(record.get("dimension") or "").strip().lower()
        label_id = str(record.get("label_id") or record.get("label") or "").strip()
        assignment_method = str(record.get("assignment_method") or "manual").strip().lower()
        review_status = str(record.get("review_status") or "pending")
        if transaction_id:
            transaction_labels.append(TransactionLabel(transaction_id, dimension, label_id, assignment_method, review_status))

    workbook.close()

    return WorkbookSchema(
        path=str(path),
        month_sheets=tuple(month_sheets),
        required_columns=required_columns,
        header_rows=header_rows,
        category_choices=tuple(dict.fromkeys(category_choices)),
        category_validation_sources=tuple(dict.fromkeys(validation_sources)),
        formula_managed_cells=tuple(formula_cells),
        supported_features=tuple(sorted(supported_features)),
        table_ranges=table_ranges,
        taxonomy_nodes=tuple(nodes),
        merchants=tuple(merchants),
        merchant_aliases=tuple(aliases),
        transaction_labels=tuple(transaction_labels),
        issues=tuple(issues),
    )
