export type UserRole = 'admin' | 'operator' | 'reviewer';
export type EditableUserRole = Exclude<UserRole, 'admin'>;

export type ListResponse<T> = {
  items: T[];
  total: number;
  page: number;
  size: number;
};

export type LoginPayload = {
  login: string;
  password: string;
};

export type MeDto = {
  id: number;
  username: string;
  full_name: string;
  role: UserRole;
  workstation_ids: number[];
};

export type WorkstationDto = {
  id: number;
  name: string;
};

export type AdminUserDto = {
  id: number;
  username: string;
  full_name: string;
  role: UserRole;
  workstations: WorkstationDto[];
};

export type CreateUserPayload = {
  full_name: string;
  password: string;
  role: EditableUserRole;
};

export type UpdateUserPayload = {
  password?: string;
  role?: EditableUserRole;
  workstation_ids?: number[];
};

export type CatalogStatus = 'active' | 'inactive';

export type BaseCatalogDto = {
  id: number;
  name: string;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
};

export type UnitDto = BaseCatalogDto & {
  symbol: string;
};

export type UnitPayload = {
  name: string;
  symbol: string;
};

export type UnitUpdatePayload = Partial<UnitPayload>;

export type ItemSummary = {
  id: number;
  name: string;
  unit_id: number;
  description: string | null;
};

export type UnitSummary = {
  id: number;
  name: string;
  symbol: string;
};

export type WorkstationSummary = {
  id: number;
  name: string;
};

export type OperationTypeSummary = {
  id: number;
  name: string;
};

export type RouteMaterial = {
  input_item_id: number | null;
  source_route_key: string | null;
  quantity: string;
};
export type ItemRoute = {
  key: string;
  name: string;
  output_quantity: string;
  steps: {
    operation_type_id: number;
    workstation_id: number;
    labor_minutes?: number | null;
    materials: RouteMaterial[];
  }[];
};

export type ItemDto = BaseCatalogDto & {
  input_warehouse_id: number | null;
  output_warehouse_id: number | null;
  routes: ItemRoute[];
  group_uuid: string;
  is_main: boolean;
  variants: ItemDto[];
  unit_id: number;
  unit: UnitSummary;
  description: string | null;
  is_product: boolean;
};

export type ItemPayload = {
  input_warehouse_id?: number | null;
  output_warehouse_id?: number | null;
  routes?: ItemRoute[];
  name: string;
  unit_id: number;
  description?: string | null;
  is_product?: boolean;
};

export type ItemUpdatePayload = Partial<ItemPayload>;

export type OperationTypeDto = {
  id: number;
  name: string;
};

export type WorkstationPayload = {
  name: string;
};

export type WorkstationUpdatePayload = Partial<WorkstationPayload>;

export type OperationTypePayload = {
  name: string;
};

export type OperationTypeUpdatePayload = Partial<OperationTypePayload>;

export type CatalogResource = 'units' | 'items' | 'workstations' | 'operation-types';

export type CatalogDtoMap = {
  units: UnitDto;
  items: ItemDto;
  workstations: WorkstationDto;
  'operation-types': OperationTypeDto;
};

export type CatalogPayloadMap = {
  units: UnitPayload;
  items: ItemPayload;
  workstations: WorkstationPayload;
  'operation-types': OperationTypePayload;
};

export type CatalogUpdatePayloadMap = {
  units: UnitUpdatePayload;
  items: ItemUpdatePayload;
  workstations: WorkstationUpdatePayload;
  'operation-types': OperationTypeUpdatePayload;
};

export type OrderLinePayload = {
  item_id: number;
  quantity: string;
};

export type OrderPriority = 'medium' | 'high';
export type OrderStatus = 'created' | 'reserved';

export type UpdateOrderPayload = {
  priority?: OrderPriority | null;
  deadline?: string | null;
};

export type CreateOrderPayload = UpdateOrderPayload & {
  number: string;
  lines: OrderLinePayload[];
};

export type OrderLineDto = {
  id: number;
  item_id: number;
  quantity: string;
};

export type OrderDto = {
  id: number;
  number: string;
  status: OrderStatus;
  priority: OrderPriority | null;
  deadline: string | null;
  created_at: string;
  updated_at: string;
  lines: OrderLineDto[];
};

export type OrderDetailDto = OrderDto & {
  tasks: TaskDto[];
};

export type TaskType = 'operation' | 'quality_review';
export const taskStatuses = [
  'waiting_reservation',
  'in_progress',
  'waiting',
  'to_do',
  'blocked',
  'done',
  'cancelled',
] as const;
export type TaskStatus = (typeof taskStatuses)[number];
export type TaskUpdateStatus = TaskStatus | 'rejected';

export type TaskDto = {
  id: number;
  name: string;
  routes: TaskRouteDto[];
  route_key: string | null;
  step_number: number | null;
  workstation_id: number | null;
  task_type: TaskType;
  status: TaskStatus;
  description: string | null;
  planned_quantity: string;
  actual_quantity: string;
  defect_quantity: string;
  order_id: number;
  order: Pick<OrderDto, 'id' | 'number' | 'priority' | 'deadline'>;
  order_line_id: number;
  item_id: number;
  item: {
    id: number;
    name: string;
    unit_id: number;
  };
  dependencies: TaskDependencyDto[];
  executor_id: number | null;
  created_at: string;
  updated_at: string;
};

export type TaskDependencyDto = {
  id: number;
  name: string;
  description: string | null;
  status: TaskStatus;
  item: { id: number; name: string; unit_id: number };
};

export type TaskRouteDto = {
  key: string;
  name: string;
  planned_quantity: string;
  steps: {
    operation_type_id: number;
    workstation_id: number;
    labor_minutes?: number | null;
    operation: string;
    workstation: string;
    materials: {
      input_item_id: number | null;
      source_route_key: string | null;
      name: string;
      quantity: string;
      unit: string;
    }[];
  }[];
};

export type UpdateTaskPayload = {
  status: TaskUpdateStatus;
  actual_quantity_delta?: string;
  defect_quantity_delta?: string;
  comment?: string;
};

export type ApiErrorBody = {
  detail?: unknown;
  message?: unknown;
};

export type CycleConflictDetail = {
  message: string;
  item_id: number;
  item_name: string;
};

export type WarehouseDto = { id: number; name: string };
export type StockMovementDto = {
  operation_id: string;
  action: 'add' | 'remove' | 'reserve' | 'release' | 'return';
  created_at: string;
  user_id: number;
  user_name: string;
  order_id: number | null;
  lines: {
    item_id: number;
    task_id: number | null;
    item_name: string;
    quantity: string;
    unit: string;
  }[];
};
export type WarehouseStockDto = {
  id: number;
  warehouse_id: number;
  item_id: number;
  item_name: string;
  unit_id: number;
  unit: string;
  quantity: string;
  reserved_quantity: string;
};

export type StockAdjustment = {
  action: 'add' | 'remove';
  lines: { item_id: number; quantity: string }[];
};
