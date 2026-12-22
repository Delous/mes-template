'use client';

import type { WarehouseStockDto } from '@/types/api';
import { formatQuantity } from '@/lib/format';
import { Table } from '@radix-ui/themes';

export function StockTable({ items }: { items: WarehouseStockDto[] }) {
  return (
    <Table.Root variant="surface" layout="fixed" aria-label="Склад">
      <Table.Header>
        <Table.Row>
          <Table.ColumnHeaderCell>Номенклатура</Table.ColumnHeaderCell>
          <Table.ColumnHeaderCell align="right">Количество</Table.ColumnHeaderCell>
          <Table.ColumnHeaderCell align="right">Зарезервировано</Table.ColumnHeaderCell>
        </Table.Row>
      </Table.Header>
      <Table.Body>
        {items.map((item) => (
          <Table.Row key={item.item_id}>
            <Table.RowHeaderCell style={{ overflowWrap: 'anywhere' }}>
              {item.item_name}
            </Table.RowHeaderCell>
            <Table.Cell align="right">
              {formatQuantity(item.quantity)} {item.unit}
            </Table.Cell>
            <Table.Cell align="right">
              {formatQuantity(item.reserved_quantity)} {item.unit}
            </Table.Cell>
          </Table.Row>
        ))}
      </Table.Body>
    </Table.Root>
  );
}
