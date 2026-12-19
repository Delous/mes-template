'use client';

import { getAllCatalog, getCatalog, updateCatalogItem } from '@/lib/api';
import { useListQuery } from '@/lib/use-list-query';
import type { ItemDto, UnitDto } from '@/types/api';
import { useCallback, useEffect, useState } from 'react';
import { normalizeApiError } from '@/lib/api';
import { pageSize } from '../items/model';

export function useStockPage() {
  const [items, setItems] = useState<ItemDto[]>([]);
  const [units, setUnits] = useState<UnitDto[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const { query, setQuery, page, setPage } = useListQuery('name_asc');

  useEffect(() => {
    let active = true;
    void getAllCatalog('units')
      .then((listed) => {
        if (active) setUnits(listed);
      })
      .catch((e) => {
        if (active) setError(normalizeApiError(e));
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    const timer = setTimeout(async () => {
      setError(null);
      try {
        // Every item, including variants, has its own stock balance.
        const listed = await getCatalog('items', page, pageSize, false, false, false, query);
        if (!active) return;
        if (page > 1 && !listed.items.length) {
          setPage(Math.max(1, Math.ceil(listed.total / pageSize)));
          return;
        }
        setItems(listed.items);
        setTotal(listed.total);
      } catch (e) {
        if (active) setError(normalizeApiError(e));
      } finally {
        if (active) setLoading(false);
      }
    }, 250);
    return () => {
      clearTimeout(timer);
      active = false;
    };
  }, [page, query, setPage]);

  const saveQuantity = useCallback(async (id: number, quantity: string) => {
    const saved = await updateCatalogItem('items', id, { quantity_in_stock: quantity });
    setItems((current) => current.map((item) => (item.id === id ? saved : item)));
  }, []);

  return { items, units, query, setQuery, page, setPage, total, loading, error, saveQuantity };
}
