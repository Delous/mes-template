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
import { Card } from '@radix-ui/themes';

export default function StockPage() {
  const model = useStockPage();
  return (
    <PageLayout>
      <PageHeader
        title="Склад"
        description={
          !model.loading && !model.error && !model.warehouseId ? 'Склад не настроен.' : undefined
        }
        action={
          model.warehouseId ? (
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
      <PageFilters model={model} />
      {model.loading ? (
        <LoadingState />
      ) : !model.items.length ? (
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
    </PageLayout>
  );
}
