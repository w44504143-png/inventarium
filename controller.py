#!/usr/bin/env python3
"""
Controller layer for Inventarium - SQL builders and domain logic.

This module provides the Controller class, which extends DBMS with SQL query builders
and domain-specific business logic for inventory management.

Architecture:
    - DBMS: Base database layer (connection + basic read/write)
    - Controller: This layer (SQL builders + domain logic)
    - Engine: Main orchestrator (combines Controller + Tools)

Responsibilities:
    - Build SQL queries for INSERT/UPDATE/DELETE operations
    - Implement domain-specific data retrieval methods
    - Window instance management and refresh coordination

Classes:
    Controller: SQL builder and domain logic layer

Author: 1966bc (Giuseppe Costanzi)
License: GNU GPL v3
Version: I (SQLite Edition)
"""
import sys
import inspect
import re
from typing import Optional, List, Dict, Any, Union


class Controller:
    """
    Controller layer - SQL builders and domain logic for Inventarium.

    Extends DBMS with application-specific database operations and SQL query builders.
    """

    def __str__(self) -> str:
        return "class: %s\nMRO: %s" % (self.__class__.__name__,
                                        [x.__name__ for x in Controller.__mro__])

    def get_selected(self, table: str, field: str, pk: Any) -> Optional[Dict[Union[int, str], Any]]:
        """
        Return a single row from the given table.

        Backward compatible behavior:
          - numeric keys:    record[0], record[1], ...  (old style)
          - named keys:      record['column_name']      (new style)

        Args:
            table: table name
            field: column name used in WHERE clause (usually PK)
            pk: value to match in the WHERE clause

        Returns:
            Hybrid dictionary (both int and str keys) or None if no row is found

        Raises:
            ValueError: If table or field name contains invalid characters
        """
        # Validate table and field names to prevent SQL injection
        if not re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', table):
            raise ValueError(
                f"Invalid SQL table name: '{table}'. "
                f"Must match pattern: ^[a-zA-Z_][a-zA-Z0-9_]*$"
            )
        if not re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', field):
            raise ValueError(
                f"Invalid SQL column name: '{field}'. "
                f"Must match pattern: ^[a-zA-Z_][a-zA-Z0-9_]*$"
            )

        sql = f"SELECT * FROM {table} WHERE {field} = ?;"
        row = self.read(False, sql, (pk,))

        if row is None:
            return None

        hybrid = {}

        # Preserve order from read: Python 3.7+ dicts are ordered.
        for idx, (col, value) in enumerate(row.items()):
            # Old style: record[0], record[1], ...
            hybrid[idx] = value
            # New style: record['column_name']
            hybrid[col] = value

        return hybrid

    def refresh_windows_for_table(self, table_name: str) -> None:
        """
        Central dispatcher for cross-window GUI refreshes after editing lookup tables.
        """
        registry = getattr(self, "dict_instances", None)
        if not registry:
            return

        # Mapping of table changes to windows that need refresh
        mapping = {
            "products": ("packages", "batches", "main"),
            "packages": ("batches", "items", "main"),
            "batches": ("labels", "main"),
            "suppliers": ("packages",),
            "categories": ("packages", "locations"),
            "conservations": ("packages", "locations"),
            "locations": ("packages",),
            "requests": ("items", "deliveries"),
            "items": ("deliveries",),
        }

        # Default refresh methods for each window type
        refresh_methods = {
            "main": "refresh",
            "packages": "refresh",
            "batches": "refresh",
            "labels": "refresh",
            "items": "refresh",
            "deliveries": "refresh",
        }

        targets = mapping.get(table_name, ())
        if not targets:
            return

        for name in targets:
            win = registry.get(name)
            if not win:
                continue

            try:
                if callable(getattr(win, "winfo_exists", None)) and not win.winfo_exists():
                    continue

                method_name = refresh_methods.get(name, "refresh")
                if method_name and hasattr(win, method_name):
                    getattr(win, method_name)()

            except Exception as e:
                print(f"Error refreshing {name}: {e}")

    # -------------------------------------------------------------------------
    # Domain-specific queries for Inventarium
    # -------------------------------------------------------------------------

    def get_stock(self, package_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Get stock levels (labels in stock) for packages.

        Args:
            package_id: Optional filter by package

        Returns:
            List of stock records
        """
        sql = """
            SELECT
                p.product_id,
                p.reference AS product_code,
                p.description AS product_name,
                pk.package_id,
                pk.reference AS supplier_code,
                pk.packaging,
                s.description AS supplier,
                c.description AS category,
                l.description AS location,
                COUNT(CASE WHEN lb.status = 1 THEN 1 END) AS in_stock,
                COUNT(CASE WHEN lb.status = 0 THEN 1 END) AS used,
                COUNT(CASE WHEN lb.status = -1 THEN 1 END) AS cancelled
            FROM products p
            JOIN packages pk ON pk.product_id = p.product_id
            LEFT JOIN suppliers s ON s.supplier_id = pk.supplier_id
            LEFT JOIN categories c ON c.category_id = pk.category_id
            LEFT JOIN locations l ON l.location_id = pk.location_id
            LEFT JOIN batches b ON b.package_id = pk.package_id
            LEFT JOIN labels lb ON lb.batch_id = b.batch_id
            WHERE p.status = 1 AND pk.status = 1
        """

        args = ()
        if package_id:
            sql += " AND pk.package_id = ?"
            args = (package_id,)

        sql += " GROUP BY pk.package_id ORDER BY p.description"

        return self.read(True, sql, args) or []

    def get_expiring_batches(self, days: int = 90) -> List[Dict[str, Any]]:
        """
        Get batches expiring within specified days.

        Args:
            days: Number of days to look ahead (default 90)

        Returns:
            List of expiring batch records
        """
        sql = """
            SELECT
                p.description AS product_name,
                pk.packaging,
                b.batch_id,
                b.description AS lot,
                b.expiration,
                CAST(julianday(b.expiration) - julianday('now') AS INTEGER) AS days_left,
                COUNT(CASE WHEN lb.status = 1 THEN 1 END) AS labels_in_stock
            FROM batches b
            JOIN packages pk ON pk.package_id = b.package_id
            JOIN products p ON p.product_id = pk.product_id
            LEFT JOIN labels lb ON lb.batch_id = b.batch_id
            WHERE b.expiration IS NOT NULL
              AND b.expiration >= date('now')
              AND b.expiration <= date('now', '+' || ? || ' days')
              AND b.status = 1
            GROUP BY b.batch_id
            ORDER BY b.expiration
        """
        return self.read(True, sql, (days,)) or []

    def get_expired_batches(self) -> List[Dict[str, Any]]:
        """
        Get expired batches that are still active.

        Returns:
            List of expired batch records
        """
        sql = """
            SELECT
                p.description AS product_name,
                pk.packaging,
                b.batch_id,
                b.description AS lot,
                b.expiration,
                CAST(julianday('now') - julianday(b.expiration) AS INTEGER) AS days_expired,
                COUNT(CASE WHEN lb.status = 1 THEN 1 END) AS labels_in_stock
            FROM batches b
            JOIN packages pk ON pk.package_id = b.package_id
            JOIN products p ON p.product_id = pk.product_id
            LEFT JOIN labels lb ON lb.batch_id = b.batch_id
            WHERE b.expiration < date('now')
              AND b.status = 1
            GROUP BY b.batch_id
            ORDER BY b.expiration DESC
        """
        return self.read(True, sql) or []

    def get_open_requests(self) -> List[Dict[str, Any]]:
        """
        Get open requests with delivery status.

        Returns:
            List of open request records
        """
        sql = """
            SELECT
                r.request_id,
                r.reference,
                r.issued,
                COUNT(i.item_id) AS total_items,
                SUM(i.quantity) AS qty_ordered,
                SUM(COALESCE((SELECT SUM(d.quantity) FROM deliveries d WHERE d.item_id=i.item_id AND d.status=1),0)) AS qty_delivered
            FROM requests r
            JOIN items i ON i.request_id = r.request_id
            WHERE r.status IN (1,2) AND i.status=1
            GROUP BY r.request_id
            ORDER BY r.issued DESC
        """
        return self.read(True, sql) or []

    def get_dashboard_request_metrics(self):
        """Return draft requests, sent requests with pending items, and pending item count."""
        sql = """SELECT
          (SELECT COUNT(*) FROM requests WHERE status=1) drafts,
          (SELECT COUNT(DISTINCT r.request_id) FROM requests r JOIN items i ON i.request_id=r.request_id
             WHERE r.status=2 AND i.status=1 AND i.quantity>COALESCE((SELECT SUM(d.quantity) FROM deliveries d WHERE d.item_id=i.item_id AND d.status=1),0)) sent_pending,
          (SELECT COUNT(*) FROM items i JOIN requests r ON r.request_id=i.request_id
             WHERE r.status=2 AND i.status=1 AND i.quantity>COALESCE((SELECT SUM(d.quantity) FROM deliveries d WHERE d.item_id=i.item_id AND d.status=1),0)) pending_items"""
        return self.read(False, sql) or {"drafts":0,"sent_pending":0,"pending_items":0}

    def get_movement_metrics(self, date_from):
        """Count post-migration inventory events using one shared time boundary."""
        sql = """SELECT
          SUM(CASE WHEN event_type IN ('load','delivery') THEN quantity ELSE 0 END) loaded,
          SUM(CASE WHEN event_type='unload' THEN quantity ELSE 0 END) unloaded,
          SUM(CASE WHEN event_type='cancel' THEN quantity ELSE 0 END) cancelled,
          COUNT(*) event_count FROM inventory_events WHERE date(occurred_at)>=date(?)"""
        row=self.read(False,sql,(date_from,)) or {}
        return {k:int(row.get(k) or 0) for k in ('loaded','unloaded','cancelled','event_count')}

    def load_label(self, batch_id: int) -> Optional[int]:
        """
        Create a new label (load into stock).

        Args:
            batch_id: Batch to create label for

        Returns:
            New label_id or None on error
        """
        tick = self.get_tick()
        sql = "INSERT INTO labels (batch_id, tick, loaded, status) VALUES (?, ?, date('now'), 1)"
        label_id = self.write(sql, (batch_id, tick))
        if label_id:
            self._record_inventory_event(label_id, "load", None, 1)
        return label_id

    def unload_label(self, label_id: int) -> Optional[int]:
        """
        Unload a label (mark as used).

        Args:
            label_id: Label to unload

        Returns:
            Rows affected or None on error
        """
        return self._change_label_status(label_id, 0, "unload")

    def cancel_label(self, label_id: int) -> Optional[int]:
        """
        Cancel a label (mark as error).

        Args:
            label_id: Label to cancel

        Returns:
            Rows affected or None on error
        """
        return self._change_label_status(label_id, -1, "cancel")

    def restore_label(self, label_id: int) -> Optional[int]:
        """
        Restore a cancelled or used label back to stock.

        Args:
            label_id: Label to restore

        Returns:
            Rows affected or None on error
        """
        return self._change_label_status(label_id, 1, "restore")

    def _change_label_status(self, label_id, target, event_type):
        row = self.read(False, "SELECT status FROM labels WHERE label_id = ?", (label_id,))
        if not row or row["status"] == target:
            return None
        unloaded = "date('now')" if target == 0 else "NULL"
        result = self.write(f"UPDATE labels SET unloaded = {unloaded}, status = ? WHERE label_id = ? AND status = ?", (target, label_id, row["status"]))
        if result:
            self._record_inventory_event(label_id, event_type, row["status"], target)
        return result

    def _record_inventory_event(self, label_id, event_type, previous_status, new_status, source="application"):
        sql = """INSERT INTO inventory_events(label_id,batch_id,package_id,event_type,previous_status,new_status,source)
                 SELECT lb.label_id,lb.batch_id,b.package_id,?,?,?,? FROM labels lb JOIN batches b ON b.batch_id=lb.batch_id WHERE lb.label_id=?"""
        return self.write(sql, (event_type, previous_status, new_status, source, label_id))

    def get_label_info(self, code: int) -> Optional[Dict[str, Any]]:
        """
        Get complete label information by tick or label_id.

        Args:
            code: Label tick (barcode) or label_id

        Returns:
            Dict with label details or None if not found
        """
        sql = """
            SELECT
                lb.label_id,
                lb.tick,
                lb.status,
                lb.loaded,
                lb.unloaded,
                b.description AS lot,
                b.expiration,
                CAST(julianday(b.expiration) - julianday('now') AS INTEGER) AS days_left,
                p.reference AS product_code,
                p.description AS product_name,
                pk.packaging,
                pk.reference AS supplier_code,
                s.description AS supplier,
                c.description AS category,
                l.description AS location,
                con.description AS conservation
            FROM labels lb
            JOIN batches b ON b.batch_id = lb.batch_id
            JOIN packages pk ON pk.package_id = b.package_id
            JOIN products p ON p.product_id = pk.product_id
            LEFT JOIN suppliers s ON s.supplier_id = pk.supplier_id
            LEFT JOIN categories c ON c.category_id = pk.category_id
            LEFT JOIN locations l ON l.location_id = pk.location_id
            LEFT JOIN conservations con ON con.conservation_id = pk.conservation_id
            WHERE lb.tick = ? OR lb.label_id = ?
        """
        return self.read(False, sql, (code, code))

    # -------------------------------------------------------------------------
    # Settings management
    # -------------------------------------------------------------------------

    def get_setting(self, key: str, default: str = "") -> str:
        """
        Get a setting value by key.

        Args:
            key: Setting key name
            default: Default value if not found

        Returns:
            Setting value or default
        """
        sql = "SELECT value FROM settings WHERE key = ?"
        row = self.read(False, sql, (key,))
        if row:
            return row["value"] or default
        return default

    def set_setting(self, key: str, value: str) -> Optional[int]:
        """
        Set a setting value (inserts if not exists).

        Args:
            key: Setting key name
            value: Value to set

        Returns:
            Rows affected or None on error
        """
        sql = "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)"
        return self.write(sql, (key, value))

    # -------------------------------------------------------------------------
    # Memos (informal notes - "foglio sul frigo")
    # -------------------------------------------------------------------------

    def get_memos(self, include_done: bool = False) -> List[Dict[str, Any]]:
        """
        Get memos (active by default).

        Args:
            include_done: If True, include completed memos

        Returns:
            List of memo records
        """
        if include_done:
            sql = "SELECT * FROM memos ORDER BY status DESC, created_at DESC"
            return self.read(True, sql) or []
        else:
            sql = "SELECT * FROM memos WHERE status = 1 ORDER BY created_at DESC"
            return self.read(True, sql) or []

    def add_memo(self, text: str) -> Optional[int]:
        """
        Add a new memo.

        Args:
            text: Memo text

        Returns:
            New memo_id or None on error
        """
        sql = "INSERT INTO memos (text) VALUES (?)"
        return self.write(sql, (text.strip(),))

    def complete_memo(self, memo_id: int) -> Optional[int]:
        """
        Mark a memo as done.

        Args:
            memo_id: Memo to complete

        Returns:
            Rows affected or None on error
        """
        sql = "UPDATE memos SET status = 0 WHERE memo_id = ?"
        return self.write(sql, (memo_id,))

    def delete_memo(self, memo_id: int) -> Optional[int]:
        """
        Delete a memo permanently.

        Args:
            memo_id: Memo to delete

        Returns:
            Rows affected or None on error
        """
        sql = "DELETE FROM memos WHERE memo_id = ?"
        return self.write(sql, (memo_id,))
