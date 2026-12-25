import { toDecimal } from '../../../lib/format';
import type { ItemDto, ItemPayload, ItemRoute } from '@/types/api';

export const pageSize = 20;

export type ItemRouteDraft = Omit<ItemRoute, 'steps'> & {
  steps: (Omit<ItemRoute['steps'][number], 'labor_minutes'> & { labor_minutes: string })[];
};

export type ItemDraft = {
  input_warehouse_id: number | null;
  output_warehouse_id: number | null;
  name: string;
  unit_id: number;
  description: string;
  is_product: boolean;
  routes: ItemRouteDraft[];
};

export type TreeNode = {
  item: ItemDto;
  quantity: string | null;
  repeated: boolean;
  children: TreeNode[];
};

export function emptyDraft(unit_id: number): ItemDraft {
  return {
    name: '',
    input_warehouse_id: null,
    output_warehouse_id: null,
    unit_id,
    description: '',
    is_product: false,
    routes: [],
  };
}

export function fromItem(item: ItemDto): ItemDraft {
  return {
    name: item.name,
    input_warehouse_id: item.input_warehouse_id,
    output_warehouse_id: item.output_warehouse_id,
    unit_id: item.unit_id,
    description: item.description ?? '',
    is_product: item.is_product,
    routes: structuredClone(item.routes).map((route) => ({
      ...route,
      steps: route.steps.map((step) => ({
        ...step,
        labor_minutes: step.labor_minutes == null ? '' : String(step.labor_minutes),
      })),
    })),
  };
}

export function canSave(d: ItemDraft) {
  return Boolean(
    d.name.trim() &&
    d.unit_id &&
    d.routes.every(
      (r) =>
        r.name.trim() &&
        Number(r.output_quantity) > 0 &&
        r.steps.length &&
        r.steps[0].materials.length &&
        r.steps.every(
          (step) =>
            step.operation_type_id &&
            step.workstation_id &&
            (step.labor_minutes === '' ||
              (/^\d+$/.test(step.labor_minutes) && Number(step.labor_minutes) <= 2147483647)) &&
            step.materials.every(
              (m) => (m.input_item_id || m.source_route_key) && Number(m.quantity) > 0,
            ),
        ),
    ),
  );
}

export function toItemPayload(draft: ItemDraft): ItemPayload {
  return {
    name: draft.name.trim(),
    input_warehouse_id: draft.input_warehouse_id,
    output_warehouse_id: draft.output_warehouse_id,
    unit_id: draft.unit_id,
    description: draft.description.trim() || null,
    is_product: draft.is_product,
    routes: draft.routes.map((route) => ({
      ...route,
      output_quantity: toDecimal(String(route.output_quantity)),
      steps: route.steps.map((step) => ({
        ...step,
        labor_minutes: step.labor_minutes === '' ? null : Number(step.labor_minutes),
        materials: step.materials.map((material) => ({
          ...material,
          quantity: toDecimal(String(material.quantity)),
        })),
      })),
    })),
  };
}
