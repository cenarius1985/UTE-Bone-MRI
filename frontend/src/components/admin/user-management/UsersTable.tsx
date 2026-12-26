import { useUiText } from 'components/Language';
import { useLabels } from 'components/Language';
import React from 'react';
import Swal from 'sweetalert2';
import CardMenu from 'components/card/CardMenu';
import Card from 'components/card';
import { MdCancel, MdCheckCircle, MdOutlineError, MdDelete, MdEdit } from 'react-icons/md';
import { AllowedUser, UserRole } from '../../../types/user.types';

import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  SortingState,
  useReactTable,
} from '@tanstack/react-table';

const columnHelper = createColumnHelper<AllowedUser>();

export default function UsersTable(props: {
  tableData: AllowedUser[],
  onDelete: (id: string) => void,
  onRoleChange: (id: string, newRole: UserRole) => void,
  onToggleStatus: (id: string, isActive: boolean) => void
}) {
  const uiText = useUiText();
  const tr = useLabels();
  const { tableData, onDelete, onRoleChange, onToggleStatus } = props;
  const [sorting, setSorting] = React.useState<SortingState>([]);
  
  const columns = [
    columnHelper.accessor('email', {
      id: 'email',
      header: () => (
        <p className="text-sm font-bold text-gray-600 dark:text-white">{tr('CORREO')}</p>
      ),
      cell: (info) => (
        <p className="text-sm font-bold text-navy-700 dark:text-white">
          {info.getValue()}
        </p>
      ),
    }),
    columnHelper.accessor('role', {
      id: 'role',
      header: () => (
        <p className="text-sm font-bold text-gray-600 dark:text-white">{tr('ROL')}</p>
      ),
      cell: (info) => (
        <select 
          value={info.getValue()} 
          onChange={(e) => onRoleChange(info.row.original.id!, e.target.value as UserRole)}
          className="text-sm font-bold text-navy-700 dark:text-white bg-transparent border border-gray-200 rounded p-1"
        >
          {Object.values(UserRole).map((role) => (
            <option key={role} value={role}>{role}</option>
          ))}
        </select>
      ),
    }),
    columnHelper.accessor('isActive', {
      id: 'status',
      header: () => (
        <p className="text-sm font-bold text-gray-600 dark:text-white">
          {tr('ESTADO')}
        </p>
      ),
      cell: (info) => (
        <div className="flex items-center cursor-pointer" onClick={() => onToggleStatus(info.row.original.id!, !info.getValue())}>
          {info.getValue() ? (
            <MdCheckCircle className="me-1 text-green-500 dark:text-green-300 h-5 w-5" />
          ) : (
            <MdCancel className="me-1 text-red-500 dark:text-red-300 h-5 w-5" />
          )}
          <p className="text-sm font-bold text-navy-700 dark:text-white">
            {info.getValue() ? uiText("Active") : uiText("Inactive")}
          </p>
        </div>
      ),
    }),
    columnHelper.accessor('assignedBy', {
      id: 'assignedBy',
      header: () => (
        <p className="text-sm font-bold text-gray-600 dark:text-white">{tr('ASIGNADO POR')}</p>
      ),
      cell: (info) => (
        <p className="text-sm font-bold text-navy-700 dark:text-white">
          {info.getValue()}
        </p>
      ),
    }),
    columnHelper.display({
      id: 'actions',
      header: () => (
        <p className="text-sm font-bold text-gray-600 dark:text-white">{tr('ACCIONES')}</p>
      ),
      cell: (info) => (
        <div className="flex items-center gap-2">
          <button
            onClick={async () => {
              const result = await Swal.fire({
                icon: 'warning',
                title: uiText("Eliminar usuario"),
                text: uiText("¿Estás seguro de eliminar este usuario?"),
                showCancelButton: true,
                confirmButtonText: uiText("Sí, eliminar"),
                cancelButtonText: uiText("Cancelar"),
                confirmButtonColor: '#EF4444',
                cancelButtonColor: '#6B7280',
              });
              if (result.isConfirmed) onDelete(info.row.original.id!);
            }}
            className="text-red-500 hover:text-red-700"
          >
            <MdDelete className="h-5 w-5" />
          </button>
        </div>
      ),
    }),
  ];

  const table = useReactTable({
    data: tableData,
    columns,
    state: {
      sorting,
    },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    debugTable: true,
  });

  return (
    <Card extra={'w-full h-full px-6 pb-6 sm:overflow-x-auto'}>
      <div className="relative flex items-center justify-between pt-4">
        <div className="text-xl font-bold text-navy-700 dark:text-white">
          {uiText("Gestión de Usuarios Permitidos")}
        </div>
        <CardMenu />
      </div>

      <div className="mt-8 overflow-x-scroll xl:overflow-x-hidden">
        <table className="w-full">
          <thead>
            {table.getHeaderGroups().map((headerGroup) => (
              <tr key={headerGroup.id} className="!border-px !border-gray-400">
                {headerGroup.headers.map((header) => {
                  return (
                    <th
                      key={header.id}
                      colSpan={header.colSpan}
                      onClick={header.column.getToggleSortingHandler()}
                      className="cursor-pointer border-b border-gray-200 pb-2 pr-4 pt-4 text-start dark:border-white/30"
                    >
                      <div className="items-center justify-between text-xs text-gray-200">
                        {flexRender(
                          header.column.columnDef.header,
                          header.getContext(),
                        )}
                        {{
                          asc: '',
                          desc: '',
                        }[header.column.getIsSorted() as string] ?? null}
                      </div>
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {table
              .getRowModel()
              .rows
              .map((row) => {
                return (
                  <tr key={row.id}>
                    {row.getVisibleCells().map((cell) => {
                      return (
                        <td
                          key={cell.id}
                          className="min-w-[150px] border-white/0 py-3  pr-4"
                        >
                          {flexRender(
                            cell.column.columnDef.cell,
                            cell.getContext(),
                          )}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
