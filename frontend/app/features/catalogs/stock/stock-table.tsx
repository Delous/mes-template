'use client';

import { normalizeApiError } from '@/lib/api';
import type { ItemDto } from '@/types/api';
import { Table, Text, TextField } from '@radix-ui/themes';
import { useEffect, useId, useRef, useState } from 'react';

function StockQuantity({
  item,
  onSave,
}: {
  item: ItemDto;
  onSave: (id: number, quantity: string) => Promise<void>;
}) {
  const [value, setValue] = useState(item.quantity_in_stock);
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const errorId = useId();
  useEffect(() => {
    setValue(item.quantity_in_stock);
  }, [item.quantity_in_stock]);

  async function save() {
    if (savingRef.current) return;
    const quantity = value.trim().replace(',', '.');
    if (!/^\d+(?:\.\d{1,2})?$/.test(quantity)) {
      setError('Введите число от 0, до двух знаков после запятой.');
      return;
    }
    if (Number(quantity) === Number(item.quantity_in_stock)) {
      setValue(item.quantity_in_stock);
      setError(null);
      return;
    }
    savingRef.current = true;
    setSaving(true);
    setError(null);
    try {
      await onSave(item.id, quantity);
    } catch (e) {
      setError(normalizeApiError(e));
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return (
    <>
      <TextField.Root
        aria-label={`На складе: ${item.name} (${item.unit.symbol})`}
        aria-invalid={Boolean(error)}
        aria-describedby={error ? errorId : undefined}
        inputMode="decimal"
        maxLength={12}
        style={{ width: '12ch', maxWidth: '100%' }}
        value={value}
        disabled={saving}
        onChange={(event) => {
          setValue(event.target.value);
          setError(null);
        }}
        onBlur={() => void save()}
        onKeyDown={(event) => {
          if (event.key === 'Enter') event.currentTarget.blur();
          if (event.key === 'Escape') {
            setValue(item.quantity_in_stock);
            setError(null);
          }
        }}
      />
      {error ? (
        <Text id={errorId} as="div" size="1" color="red" role="alert" mt="1">
          {error}
        </Text>
      ) : null}
    </>
  );
}

export function StockTable({
  items,
  onSave,
}: {
  items: ItemDto[];
  onSave: (id: number, quantity: string) => Promise<void>;
}) {
  return (
    <Table.Root variant="surface" layout="fixed" aria-label="Склад">
      <colgroup>
        <col />
        <col style={{ width: 'calc(12ch + 2 * var(--space-3))' }} />
      </colgroup>
      <Table.Header>
        <Table.Row>
          <Table.ColumnHeaderCell>Номенклатура</Table.ColumnHeaderCell>
          <Table.ColumnHeaderCell>Количество</Table.ColumnHeaderCell>
        </Table.Row>
      </Table.Header>
      <Table.Body>
        {items.map((item) => (
          <Table.Row key={item.id} align="start">
            <Table.RowHeaderCell style={{ overflowWrap: 'anywhere' }}>
              {item.name}
            </Table.RowHeaderCell>
            <Table.Cell style={{ overflowWrap: 'anywhere' }}>
              <StockQuantity item={item} onSave={onSave} />
            </Table.Cell>
          </Table.Row>
        ))}
      </Table.Body>
    </Table.Root>
  );
}
