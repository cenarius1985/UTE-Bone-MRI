'use client';
import { useUiText } from 'components/Language';
import { useEffect, useState } from 'react';
import Swal from 'sweetalert2';
import { UserManagementService } from 'services/user-management.service';
import { AllowedUser, UserRole } from 'types/user.types';
import UsersTable from 'components/admin/user-management/UsersTable';
import InputField from 'components/fields/InputField';
import Card from 'components/card';

import AdminGuard from 'components/auth/AdminGuard';

const UserManagement = () => {
  return (
    <AdminGuard>
      <UserManagementContent />
    </AdminGuard>
  );
};

const UserManagementContent = () => {
  const uiText = useUiText();
  const [users, setUsers] = useState<AllowedUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [newEmail, setNewEmail] = useState('');
  const [newRole, setNewRole] = useState<UserRole>(UserRole.VIEWER);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const fetchUsers = async () => {
    try {
      setLoading(true);
      const data = await UserManagementService.getAllUsers();
      setUsers(data);
    } catch (err) {
      console.error(err);
      setError('Error al cargar usuarios');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchUsers();
    // Initialize seed if needed (safe to call multiple times as it checks existence)
    UserManagementService.initializeSeed();
  }, []);

  const handleAddUser = async () => {
    if (!newEmail) {
      setError('Por favor ingrese un correo');
      return;
    }

    try {
      setError(null);
      setSuccess(null);
      await UserManagementService.addUser(newEmail, newRole);
      setSuccess(`Usuario ${newEmail} agregado correctamente`);
      setNewEmail('');
      fetchUsers();
    } catch (err) {
      console.error(err);
      setError('Error al agregar usuario');
    }
  };

  const handleDeleteUser = async (userId: string) => {
    try {
      await UserManagementService.removeUser(userId);
      fetchUsers();
    } catch (err: any) {
      Swal.fire({ icon: 'error', title: uiText("Error al eliminar usuario"), text: uiText(err.message) || uiText("Error desconocido"), confirmButtonColor: '#422AFB' });
    }
  };

  const handleRoleChange = async (userId: string, newRole: UserRole) => {
    try {
      await UserManagementService.updateUserRole(userId, newRole);
      fetchUsers();
    } catch (err: any) {
      Swal.fire({ icon: 'error', title: uiText("Error al actualizar rol"), text: uiText(err.message) || uiText("Error desconocido"), confirmButtonColor: '#422AFB' });
    }
  };

  const handleToggleStatus = async (userId: string, isActive: boolean) => {
    try {
      await UserManagementService.toggleUserStatus(userId, isActive);
      fetchUsers();
    } catch (err: any) {
      Swal.fire({ icon: 'error', title: uiText("Error al cambiar estado"), text: uiText(err.message) || uiText("Error desconocido"), confirmButtonColor: '#422AFB' });
    }
  };

  return (
    <div className="flex w-full flex-col gap-5">
      <div className="w-full pt-5 lg:pt-10">
        <h4 className="text-xl font-bold text-navy-700 dark:text-white">
          {uiText("Gestión de Usuarios")}
        </h4>
      </div>

      {/* Add User Form */}
      <Card extra="w-full p-4 h-full">
        <div className="mb-4 w-full">
          <h5 className="text-lg font-bold text-navy-700 dark:text-white">
            {uiText("Agregar Nuevo Usuario")}
          </h5>
          <p className="mt-2 text-base text-gray-600 dark:text-gray-400">
            {uiText("Agregue correos a la lista blanca para permitir su registro.")}
          </p>
        </div>

        <div className="flex flex-col gap-4 md:flex-row md:items-end">
          <div className="w-full md:w-1/2">
            <InputField
              variant="auth"
              extra="mb-3"
              label={uiText("Correo Electrónico")}
              placeholder="mail@uv.cl"
              id="email"
              type="email"
              value={newEmail}
              onChange={(e: any) => setNewEmail(e.target.value)}
            />
          </div>
          
          <div className="w-full md:w-1/4 mb-3">
            <label className="text-sm text-navy-700 dark:text-white ml-1.5 font-medium">
              {uiText("Rol Asignado")}
            </label>
            <select
              value={newRole}
              onChange={(e) => setNewRole(e.target.value as UserRole)}
              className="mt-2 flex h-12 w-full items-center justify-center rounded-xl border bg-white/0 p-3 text-sm outline-none border-gray-200 dark:!border-white/10 dark:text-white"
            >
              <option value={UserRole.VIEWER}>{uiText("Visualizador")}</option>
              <option value={UserRole.OPERATOR}>{uiText("Operador")}</option>
              <option value={UserRole.ADMIN}>{uiText("Administrador")}</option>
            </select>
          </div>

          <button
            onClick={handleAddUser}
            className="mb-3 linear rounded-xl bg-brand-500 px-5 py-3 text-base font-medium text-white transition duration-200 hover:bg-brand-600 active:bg-brand-700 dark:bg-brand-400 dark:text-white dark:hover:bg-brand-300 dark:active:bg-brand-200"
          >
            {uiText("Agregar Usuario")}
          </button>
        </div>

        {error && (
          <div className="mt-2 text-red-500 text-sm">{uiText(error)}</div>
        )}
        {success && (
          <div className="mt-2 text-green-500 text-sm">{success}</div>
        )}
      </Card>

      {/* Users Table */}
      {loading ? (
        <div>{uiText("Cargando usuarios...")}</div>
      ) : (
        <UsersTable 
          tableData={users} 
          onDelete={handleDeleteUser}
          onRoleChange={handleRoleChange}
          onToggleStatus={handleToggleStatus}
        />
      )}
    </div>
  );
};

export default UserManagement;
