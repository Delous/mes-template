'use client';

import type { ItemDto, StockAdjustment } from '@/types/api';
import { Button, Dialog, Flex, Text, TextField } from '@radix-ui/themes';
import { useState } from 'react';
import { normalizeApiError } from '@/lib/api';

type Line = { itemId: string; quantity: string };

export function StockAdjustmentDialog({
  items,
  onAdjust,
}: {
  items: ItemDto[];
  onAdjust: (adjustment: StockAdjustment) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [lines, setLines] = useState<Line[]>([{ itemId: '', quantity: '' }]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const term = search.trim().toLocaleLowerCase('ru');
  const availableItems = items.filter(
    (item) =>
      item.name.toLocaleLowerCase('ru').includes(term) ||
      lines.some((line) => line.itemId === String(item.id)),
  );

  function updateLine(index: number, patch: Partial<Line>) {
    setLines((current) => current.map((line, i) => (i === index ? { ...line, ...patch } : line)));
  }

  async function submit(action: StockAdjustment['action']) {
    if (busy) return;
    if (lines.some((line) => !line.itemId || !(Number(line.quantity) > 0))) {
      setError('Выберите номенклатуру и укажите положительное количество для каждой строки.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onAdjust({
        action,
        lines: lines.map((line) => ({ item_id: Number(line.itemId), quantity: line.quantity })),
      });
      setOpen(false);
      setLines([{ itemId: '', quantity: '' }]);
      setSearch('');
    } catch (caught) {
      setError(normalizeApiError(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger>
        <Button>Изменить количество</Button>
      </Dialog.Trigger>
      <Dialog.Content maxWidth="720px">
        <Dialog.Title>Изменить количество</Dialog.Title>
        <Dialog.Description size="2" mb="3">
          Найдите номенклатуру и укажите количество для каждой позиции.
        </Dialog.Description>
        <TextField.Root
          placeholder="Поиск номенклатуры"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          mb="3"
        />
        {lines.map((line, index) => (
          <Flex key={index} gap="2" mb="2" align="center" wrap="wrap">
            <select
              aria-label={`Номенклатура ${index + 1}`}
              value={line.itemId}
              onChange={(event) => updateLine(index, { itemId: event.target.value })}
              style={{ flex: '1 1 260px', minHeight: 36 }}
            >
              <option value="">Выберите номенклатуру</option>
              {availableItems.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name} ({item.unit.symbol})
                </option>
              ))}
            </select>
            <TextField.Root
              aria-label={`Количество ${index + 1}`}
              type="number"
              min="0.01"
              step="0.01"
              placeholder="Количество"
              value={line.quantity}
              onChange={(event) => updateLine(index, { quantity: event.target.value })}
              style={{ width: 150 }}
            />
            {lines.length > 1 ? (
              <Button
                variant="soft"
                color="red"
                onClick={() => setLines((current) => current.filter((_, i) => i !== index))}
              >
                Убрать
              </Button>
            ) : null}
          </Flex>
        ))}
        <Button
          variant="soft"
          onClick={() => setLines((current) => [...current, { itemId: '', quantity: '' }])}
        >
          Добавить позицию
        </Button>
        {error ? (
          <Text as="p" color="red" role="alert" mt="3">
            {error}
          </Text>
        ) : null}
        <Flex justify="end" gap="2" mt="4" wrap="wrap">
          <Dialog.Close>
            <Button variant="soft" color="gray" disabled={busy}>
              Отмена
            </Button>
          </Dialog.Close>
          <Button disabled={busy} onClick={() => void submit('remove')}>
            Списать со склада
          </Button>
          <Button disabled={busy} onClick={() => void submit('add')}>
            Внести на склад
          </Button>
        </Flex>
      </Dialog.Content>
    </Dialog.Root>
  );
}
