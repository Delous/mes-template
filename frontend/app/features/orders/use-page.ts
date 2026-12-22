'use client';

import { toOrderView, type OrderView } from '@/lib/view-models';

import { getOrders, normalizeApiError, reserveOrder } from '@/lib/api';
import { useCallback, useEffect, useState } from 'react';
import { pageSize } from './model';

export function useOrdersPage() {
  const [orders, setOrders] = useState<OrderView[]>([]);
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [reservingId, setReservingId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadOrders = useCallback(async () => {
    setLoading(true);
    setError(null);

    try {
      const response = await getOrders(page, pageSize);
      setOrders(response.items.map(toOrderView));
      setTotal(response.total);
    } catch (caughtError) {
      setError(normalizeApiError(caughtError));
    } finally {
      setLoading(false);
    }
  }, [page]);

  async function handleReserve(id: number) {
    if (reservingId !== null) return;
    setReservingId(id);
    setError(null);
    try {
      const reserved = toOrderView(await reserveOrder(id));
      setOrders((current) => current.map((order) => (order.id === id ? reserved : order)));
    } catch (caughtError) {
      setError(normalizeApiError(caughtError));
    } finally {
      setReservingId(null);
    }
  }

  useEffect(() => {
    void loadOrders();
  }, [loadOrders]);

  return { orders, page, setPage, total, loading, error, reservingId, handleReserve };
}
export type PageModel = ReturnType<typeof useOrdersPage>;
