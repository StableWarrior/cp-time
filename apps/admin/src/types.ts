export type PaginatedResults = {
  count: number;
  next: string | null;
  previous: string | null;
  results: unknown[];
};

export type EmployeeOption = {
  id: number;
  full_name: string;
  personnel_number: string | number;
};

export type CatalogOption = {
  id: number;
  name: string;
  code: string;
};
