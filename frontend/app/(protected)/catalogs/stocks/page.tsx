'use client';

import { CatalogNav } from '@/components/catalog-nav';
import { DataTable } from '@/components/data-table';
import { Field } from '@/components/form-fields';
import { PageLayout } from '@/components/page-layout';
import { EmptyState, ErrorNotice, LoadingState, PageHeader } from '@/components/page-tools';
import { createWarehouse, getWarehouses, normalizeApiError } from '@/lib/api';
import type { WarehouseDto } from '@/types/api';
import { Button, Card, Dialog, Flex } from '@radix-ui/themes';
import { Plus } from 'lucide-react';
import Link from 'next/link';
import { useEffect, useState, type FormEvent } from 'react';

export default function WarehousesPage() {
  const [warehouses, setWarehouses] = useState<WarehouseDto[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [name, setName] = useState('');
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    getWarehouses()
      .then((rows) => {
        if (active) setWarehouses(rows);
      })
      .catch((error) => {
        if (active) setError(normalizeApiError(error));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (saving || !name.trim()) return;
    setSaving(true);
    setSaveError(null);
    try {
      const warehouse = await createWarehouse(name.trim());
      setWarehouses((rows) => [...rows, warehouse]);
      setOpen(false);
    } catch (error) {
      setSaveError(normalizeApiError(error));
    } finally {
      setSaving(false);
    }
  }

  return (
    <PageLayout>
      <PageHeader
        title="Склады"
        action={
          <Dialog.Root
            open={open}
            onOpenChange={(value) => {
              if (saving) return;
              setName('');
              setSaveError(null);
              setOpen(value);
            }}
          >
            <Dialog.Trigger>
              <Button disabled={loading}>
                <Plus size={16} />
                Добавить склад
              </Button>
            </Dialog.Trigger>
            <Dialog.Content maxWidth="440px">
              <Dialog.Title>Новый склад</Dialog.Title>
              <form onSubmit={submit}>
                <ErrorNotice message={saveError} />
                <Field label="Название склада" value={name} onChange={setName} />
                <Flex mt="4" justify="end" gap="2">
                  <Dialog.Close>
                    <Button type="button" color="gray" variant="soft" disabled={saving}>
                      Отмена
                    </Button>
                  </Dialog.Close>
                  <Button
                    type="submit"
                    disabled={saving || !name.trim() || name.trim().length > 256}
                  >
                    Добавить склад
                  </Button>
                </Flex>
              </form>
            </Dialog.Content>
          </Dialog.Root>
        }
      />
      <CatalogNav />
      <ErrorNotice message={error} />
      {loading ? (
        <LoadingState />
      ) : warehouses.length ? (
        <Card>
          <DataTable
            label="Склады"
            rows={warehouses}
            rowKey={(row) => row.id}
            columns={[
              { key: 'name', header: 'Название', cell: (row) => row.name },
              {
                key: 'actions',
                header: '',
                cell: (row) => (
                  <Flex justify="end">
                    <Button asChild size="2" variant="soft">
                      <Link href={`/catalogs/stocks/${row.id}`}>Управлять складом</Link>
                    </Button>
                  </Flex>
                ),
              },
            ]}
          />
        </Card>
      ) : (
        !error && <EmptyState label="Складов пока нет" />
      )}
    </PageLayout>
  );
}
