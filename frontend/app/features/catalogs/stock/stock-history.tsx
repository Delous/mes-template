'use client';

import { DataTable } from '@/components/data-table';
import { EmptyState, ErrorNotice, LoadingState, Pagination } from '@/components/page-tools';
import { getWarehouseHistory, normalizeApiError } from '@/lib/api';
import { formatDate, formatQuantity } from '@/lib/format';
import type { ListResponse, StockMovementDto } from '@/types/api';
import { Badge, Card, Flex, Text } from '@radix-ui/themes';
import { useEffect, useState } from 'react';
import { pageSize } from '../items/model';

const actions = {
  add: 'Поступление',
  remove: 'Списание',
  reserve: 'Резервирование',
  release: 'Снятие резерва',
  return: 'Возврат',
};

export function StockHistory({ warehouseId }: { warehouseId: number }) {
  const [page, setPage] = useState(1);
  const [history, setHistory] = useState<ListResponse<StockMovementDto> | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setError(null);
    getWarehouseHistory(warehouseId, page, pageSize)
      .then((data) => {
        if (active) setHistory(data);
      })
      .catch((error) => {
        if (active) setError(normalizeApiError(error));
      });
    return () => {
      active = false;
    };
  }, [warehouseId, page]);

  if (error) return <ErrorNotice message={error} />;
  if (!history || history.page !== page) return <LoadingState />;
  if (!history.items.length) return <EmptyState label="Операций пока нет" />;

  return (
    <>
      <Card>
        <DataTable
          label="История операций"
          rows={history.items}
          rowKey={(row) => row.operation_id}
          columns={[
            { key: 'date', header: 'Дата и время', cell: (row) => formatDate(row.created_at) },
            {
              key: 'action',
              header: 'Операция',
              cell: (row) => (
                <Flex direction="column" align="start" gap="1">
                  <Badge>{actions[row.action]}</Badge>
                  {row.action !== 'reserve' && (
                    <Text size="1" color="gray">
                      {row.order_id ? `ID заказа · ${row.order_id}` : 'Вручную'}
                    </Text>
                  )}
                </Flex>
              ),
            },
            {
              key: 'user',
              header: 'Сотрудник',
              cell: (row) => `${row.user_name} · ID ${row.user_id}`,
            },
            {
              key: 'lines',
              header: 'Номенклатура и количество',
              cell: (row) => (
                <Flex direction="column" gap="1">
                  {row.lines.map((line, index) => (
                    <Text key={index}>
                      {line.task_id && <Text color="gray">Задача №{line.task_id} · </Text>}
                      {line.item_name} · {formatQuantity(line.quantity)} {line.unit}
                    </Text>
                  ))}
                </Flex>
              ),
            },
          ]}
        />
      </Card>
      <Pagination page={page} size={pageSize} total={history.total} onPageChange={setPage} />
    </>
  );
}
