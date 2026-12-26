export enum UserRole {
  SUPER_ADMIN = 'SUPER_ADMIN',
  ADMIN = 'ADMIN',
  OPERATOR = 'OPERATOR',
  VIEWER = 'VIEWER'
}

// Niveles de acceso (accessLevel en Parse). El engranaje de administración y la
// gestión remota son visibles para ADMIN o superior (>= ADMIN_LEVEL).
export const ACCESS_LEVEL = {
  SUPER_ADMIN: 5,
  ADMIN: 4,
  OPERATOR: 2,
  VIEWER: 1,
} as const;

/** True si el accessLevel corresponde a admin o super-admin. */
export const isAdminOrSuper = (accessLevel?: number): boolean =>
  (accessLevel ?? 0) >= ACCESS_LEVEL.ADMIN;

export interface AllowedUser {
  email: string;
  role: UserRole;
  isActive: boolean;
  assignedBy?: string;
  /**
   * Timestamp de creación. **Opcional**: la fuente de datos
   * (`UserManagementService.getAllUsers`) devuelve `ManagedUser`, donde este
   * campo puede faltar. Declararlo obligatorio aquí era una promesa que nadie
   * cumplía — y el único sitio que asigna esos datos al estado ni siquiera lo
   * lee.
   */
  createdAt?: number;
  id?: string; // Firestore Doc ID
}

export interface UserProfileExtension {
  role?: UserRole;
  // ... other fields are in UserProfileData in user.service.ts
  // We might want to unify them later, but for now let's keep the existing structure 
  // and just ensure we can type the role.
}
