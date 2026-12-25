'use client';

import { normalizeApiError } from '@/lib/api';
import { formatQuantity } from '@/lib/format';
import type { ItemDto, StockAdjustment, WarehouseStockDto } from '@/types/api';
import { Box, Button, Dialog, Flex, IconButton, Text, TextField } from '@radix-ui/themes';
import { Plus, Search, X } from 'lucide-react';
import { useMemo, useState } from 'react';

type Line = { item: ItemDto; quantity: string };

type Props = {
  items: ItemDto[];
  stock: WarehouseStockDto[];
  onRefresh: () => Promise<void>;
  onAdjust: (adjustment: StockAdjustment) => Promise<void>;
};

function ItemBalance({ item, balance }: { item: ItemDto; balance?: WarehouseStockDto }) {
  const unit = item.unit.symbol;
  return (
    <Flex
      as="span"
      direction="column"
      minWidth="0"
      flexGrow="1"
      style={{ textAlign: 'left', overflowWrap: 'anywhere' }}
    >
      <Text size="2" weight="medium">
        {item.name}
      </Text>
      <Text size="1" color="gray">
        Количество: {formatQuantity(balance?.quantity ?? 0)} {unit} · Зарезервировано:{' '}
        {formatQuantity(balance?.reserved_quantity ?? 0)} {unit}
      </Text>
    </Flex>
  );
}

export function StockAdjustmentDialog({ items, stock, onRefresh, onAdjust }: Props) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [lines, setLines] = useState<Line[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const balances = useMemo(() => new Map(stock.map((row) => [row.item_id, row])), [stock]);

  const term = search.trim().toLocaleLowerCase('ru');
  const results = items.filter((item) =>
    [item.name, item.id, item.description].some((value) =>
      String(value ?? '')
        .toLocaleLowerCase('ru')
        .includes(term),
    ),
  );

  async function changeOpen(next: boolean) {
    if (busy) return;
    setOpen(next);
    if (!next) return;
    setLines([]);
    setSearch('');
    setError(null);
    await loadBalances();
  }

  async function loadBalances() {
    setLoadError(null);
    setLoading(true);
    try {
      await onRefresh();
    } catch (caught) {
      setLoadError(normalizeApiError(caught));
    } finally {
      setLoading(false);
    }
  }

  async function submit(action: StockAdjustment['action']) {
    if (busy || !lines.length) return;
    if (lines.some((line) => !(Number(line.quantity) > 0))) {
      setError('Укажите положительное количество для каждой позиции.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onAdjust({
        action,
        lines: lines.map(({ item, quantity }) => ({ item_id: item.id, quantity })),
      });
      setOpen(false);
    } catch (caught) {
      setError(normalizeApiError(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={changeOpen}>
      <Dialog.Trigger>
        <Button disabled={loading}>Изменить количество</Button>
      </Dialog.Trigger>
      <Dialog.Content maxWidth="720px">
        <Dialog.Title>Изменить количество</Dialog.Title>
        <Dialog.Description size="2" mb="3">
          Добавьте материалы из списка и укажите, сколько нужно списать или внести.
        </Dialog.Description>
        <TextField.Root
          type="search"
          aria-label="Поиск номенклатуры"
          placeholder="Название, описание или ID"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        >
          <TextField.Slot>
            <Search size={16} />
          </TextField.Slot>
        </TextField.Root>
        {loading ? (
          <Text as="p" size="2" color="gray">
            Обновляем остатки…
          </Text>
        ) : loadError ? (
          <Flex gap="2" align="center" mt="3" wrap="wrap">
            <Text size="2" color="red" role="alert">
              {loadError}
            </Text>
            <Button variant="soft" onClick={loadBalances}>
              Повторить
            </Button>
          </Flex>
        ) : (
          <Flex direction="column" gap="1" my="2" maxHeight="30vh" overflowY="auto">
            {!results.length && (
              <Text size="2" color="gray">
                Ничего не найдено
              </Text>
            )}
            {results.map((item) => {
              const selected = lines.some((line) => line.item.id === item.id);
              return (
                <Button
                  key={item.id}
                  aria-label={`Добавить ${item.name}`}
                  color="gray"
                  variant="ghost"
                  disabled={busy || selected}
                  style={{ height: 'auto', margin: 0, whiteSpace: 'normal', flexShrink: 0 }}
                  onClick={() => {
                    setLines((current) => [...current, { item, quantity: '' }]);
                    setError(null);
                    setSearch('');
                  }}
                >
                  <ItemBalance item={item} balance={balances.get(item.id)} />
                  {selected ? <Text size="1">Добавлено</Text> : <Plus size={16} />}
                </Button>
              );
            })}
          </Flex>
        )}
        {lines.length > 0 && (
          <Text as="div" size="2" weight="bold" mt="4">
            Выбранные позиции
          </Text>
        )}
        {lines.map(({ item, quantity }) => (
          <Flex key={item.id} align="center" gap="2" mt="3" wrap="wrap">
            <Box style={{ flex: '1 1 270px' }}>
              <ItemBalance item={item} balance={balances.get(item.id)} />
            </Box>
            <TextField.Root
              aria-label={`Количество для ${item.name}`}
              type="number"
              min="0.01"
              step="0.01"
              placeholder="Количество"
              disabled={busy}
              value={quantity}
              onChange={(event) => {
                const value = event.target.value;
                setLines((current) =>
                  current.map((line) =>
                    line.item.id === item.id ? { ...line, quantity: value } : line,
                  ),
                );
              }}
              style={{ width: 150 }}
            >
              <TextField.Slot side="right">{item.unit.symbol}</TextField.Slot>
            </TextField.Root>
            <IconButton
              aria-label={`Убрать ${item.name}`}
              variant="soft"
              color="red"
              disabled={busy}
              onClick={() =>
                setLines((current) => current.filter((line) => line.item.id !== item.id))
              }
            >
              <X size={16} />
            </IconButton>
          </Flex>
        ))}
        {error && (
          <Text as="p" color="red" role="alert" mt="3">
            {error}
          </Text>
        )}
        <Flex justify="end" gap="2" mt="4" wrap="wrap">
          <Dialog.Close>
            <Button variant="soft" color="gray" disabled={busy}>
              Отмена
            </Button>
          </Dialog.Close>
          <Button disabled={busy || !lines.length} onClick={() => void submit('remove')}>
            Списать со склада
          </Button>
          <Button disabled={busy || !lines.length} onClick={() => void submit('add')}>
            Внести на склад
          </Button>
        </Flex>
      </Dialog.Content>
    </Dialog.Root>
  );
}
