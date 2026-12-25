'use client';

import { CatalogNav } from '@/components/catalog-nav';
import { PageLayout } from '@/components/page-layout';
import {
  EmptyState,
  ErrorNotice,
  LoadingState,
  PageHeader,
  Pagination,
} from '@/components/page-tools';
import { pageSize } from '@/features/catalogs/items/model';
import { PageFilters } from '@/features/catalogs/items/sections';
import { StockTable } from '@/features/catalogs/stock/stock-table';
import { StockAdjustmentDialog } from '@/features/catalogs/stock/stock-adjustment-dialog';
import { useStockPage } from '@/features/catalogs/stock/use-page';
import { StockHistory } from '@/features/catalogs/stock/stock-history';
import { Card, Tabs } from '@radix-ui/themes';
import { useParams } from 'next/navigation';
import { useState } from 'react';

export default function StockPage() {
  const { id } = useParams<{ id: string }>();
  return <WarehousePage key={id} warehouseId={Number(id)} />;
}

function WarehousePage({ warehouseId }: { warehouseId: number }) {
  const model = useStockPage(warehouseId);
  const [tab, setTab] = useState('balances');
  return (
    <PageLayout>
      <PageHeader
        title={model.warehouseName || 'Склад'}
        action={
          model.warehouseName && tab === 'balances' ? (
            <StockAdjustmentDialog
              items={model.catalogItems}
              stock={model.stock}
              onRefresh={model.refreshStock}
              onAdjust={model.adjust}
            />
          ) : undefined
        }
      />
      <CatalogNav />
      <ErrorNotice message={model.error} />
      {model.loading && <LoadingState />}
      {model.warehouseName && (
        <Tabs.Root value={tab} onValueChange={setTab}>
          <Tabs.List mb="4">
            <Tabs.Trigger value="balances">Остатки</Tabs.Trigger>
            <Tabs.Trigger value="history">История операций</Tabs.Trigger>
          </Tabs.List>
          <Tabs.Content value="balances">
            <PageFilters model={model} />
            {!model.items.length ? (
              <EmptyState label="Номенклатура не найдена. Попробуйте изменить условия поиска." />
            ) : (
              <>
                <Card>
                  <StockTable items={model.items} />
                </Card>
                <Pagination
                  page={model.page}
                  size={pageSize}
                  total={model.total}
                  onPageChange={model.setPage}
                />
              </>
            )}
          </Tabs.Content>
          <Tabs.Content value="history">
            <StockHistory warehouseId={warehouseId} />
          </Tabs.Content>
        </Tabs.Root>
      )}
    </PageLayout>
  );
}
