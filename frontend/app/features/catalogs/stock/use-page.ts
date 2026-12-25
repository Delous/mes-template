'use client';

import { useEffect, useMemo, useState } from 'react';
import {
  adjustWarehouseStock,
  getAllCatalog,
  getAllItems,
  getWarehouses,
  getWarehouseStock,
  normalizeApiError,
} from '@/lib/api';
import { useListQuery } from '@/lib/use-list-query';
import type { ItemDto, StockAdjustment, UnitDto, WarehouseStockDto } from '@/types/api';
import { pageSize } from '../items/model';

export function useStockPage(warehouseId: number) {
  const [stock, setStock] = useState<WarehouseStockDto[]>([]);
  const [catalogItems, setCatalogItems] = useState<ItemDto[]>([]);
  const [units, setUnits] = useState<UnitDto[]>([]);
  const [warehouseName, setWarehouseName] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const { query, setQuery, page, setPage } = useListQuery('name_asc');

  useEffect(() => {
    let active = true;
    async function load() {
      try {
        if (!Number.isSafeInteger(warehouseId) || warehouseId <= 0)
          throw new Error('Склад не найден');
        const [warehouses, units, items, balances] = await Promise.all([
          getWarehouses(),
          getAllCatalog('units'),
          getAllItems(false),
          getWarehouseStock(warehouseId),
        ]);
        const warehouse = warehouses.find((entry) => entry.id === warehouseId);
        if (!warehouse) throw new Error('Склад не найден');
        if (!active) return;
        setUnits(units);
        setCatalogItems(items);
        setWarehouseName(warehouse.name);
        setStock(balances);
      } catch (error) {
        if (active) setError(normalizeApiError(error));
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [warehouseId]);

  const filtered = useMemo(() => {
    const search = query.search.trim().toLocaleLowerCase('ru');
    const catalog = new Map(catalogItems.map((item) => [item.id, item]));
    const rows = stock.filter((row) => {
      const item = catalog.get(row.item_id);
      if (query.unit_id !== 'all' && String(row.unit_id) !== query.unit_id) return false;
      if (query.is_product !== 'all' && String(item?.is_product) !== query.is_product) return false;
      return [row.item_name, row.item_id, item?.description].some((value) =>
        String(value ?? '')
          .toLocaleLowerCase('ru')
          .includes(search),
      );
    });
    const direction = query.sort.endsWith('_desc') ? -1 : 1;
    return rows.sort(
      (a, b) =>
        direction *
        (query.sort.startsWith('id_')
          ? a.item_id - b.item_id
          : a.item_name.localeCompare(b.item_name, 'ru')),
    );
  }, [stock, catalogItems, query]);

  async function refreshStock() {
    if (!warehouseId) throw new Error('Склад не найден');
    setStock(await getWarehouseStock(warehouseId));
    setError(null);
  }

  async function adjust(adjustment: StockAdjustment) {
    if (!warehouseId) throw new Error('Склад не найден');
    await adjustWarehouseStock(warehouseId, adjustment);
    try {
      await refreshStock();
    } catch (error) {
      setError(`Количество изменено, но обновить остатки не удалось. ${normalizeApiError(error)}`);
    }
  }

  return {
    items: filtered.slice((page - 1) * pageSize, page * pageSize),
    stock,
    refreshStock,
    total: filtered.length,
    catalogItems,
    units,
    warehouseName,
    query,
    setQuery,
    page,
    setPage,
    loading,
    error,
    adjust,
  };
}
