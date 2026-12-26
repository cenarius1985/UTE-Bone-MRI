/**
 * Parse Cloud Functions - MRI-US BDat
 */


// Función simple de prueba
Parse.Cloud.define('hello', async (request) => {
  return 'Hola ' + (request.params.name || 'mundo') + ' desde Parse Cloud!';
});

// Ejemplo de función que usa las clases de la base de datos
Parse.Cloud.define('countObjects', async (request) => {
  const { className } = request.params;
  
  if (!className) {
    throw new Parse.Error(400, 'Se requiere el parámetro className');
  }
  
  try {
    const ParseObject = Parse.Object.extend(className);
    const query = new Parse.Query(ParseObject);
    const count = await query.count();
    
    return {
      className,
      count,
      status: 'success'
    };
  } catch (error) {
    throw new Parse.Error(500, `Error al contar objetos: ${error.message}`);
  }
});

// Ejemplo de función con validación y lógica de negocio
Parse.Cloud.define('procesarDatos', async (request) => {
  const { datos, operacion } = request.params;
  
  if (!datos || !Array.isArray(datos)) {
    throw new Parse.Error(400, 'El parámetro datos debe ser un array');
  }
  
  if (!operacion) {
    throw new Parse.Error(400, 'Se requiere el parámetro operacion');
  }
  
  let resultado;
  
  switch (operacion) {
    case 'suma':
      resultado = datos.reduce((total, valor) => total + valor, 0);
      break;
    case 'promedio':
      if (datos.length === 0) {
        resultado = 0;
      } else {
        const suma = datos.reduce((total, valor) => total + valor, 0);
        resultado = suma / datos.length;
      }
      break;
    case 'maximo':
      resultado = Math.max(...datos);
      break;
    case 'minimo':
      resultado = Math.min(...datos);
      break;
    default:
      throw new Parse.Error(400, `Operación no soportada: ${operacion}`);
  }
  
  return {
    datos,
    operacion,
    resultado,
    timestamp: new Date()
  };
});

// ===============================================
// FUNCIONES DE ADMINISTRACIÓN DE USUARIOS
// ===============================================

/**
 * Obtiene todos los usuarios del sistema con paginación
 * Requiere permisos de administrador (accessLevel >= 4) O acceso temporal para configuración inicial
 */
Parse.Cloud.define('getAllUsers', async (request) => {
  // Verificar permisos del usuario actual
  const currentUser = request.user;
  if (!currentUser) {
    throw new Parse.Error(403, 'Se requiere autenticación');
  }
  
  // Verificar que sea administrador o superadmin (nivel 4 o 5)
  // TEMPORAL: Permitir acceso a cualquier usuario autenticado para configuración inicial
  const accessLevel = currentUser.get('accessLevel');
  const isTemporaryAccess = !accessLevel; // Si no tiene accessLevel definido, permitir acceso temporal
  
  if (!isTemporaryAccess && (accessLevel < 4)) {
    throw new Parse.Error(403, 'Se requieren permisos de administrador');
  }
  
  if (isTemporaryAccess) {
    console.log('⚠️ Acceso temporal concedido para configuración inicial del sistema');
  }
  
  const { limit = 100, page = 0 } = request.params;
  
  try {
    // Consultar el total de usuarios
    const total = await new Parse.Query(Parse.User).count({ useMasterKey: true });
    
    // Consultar usuarios con paginación
    const query = new Parse.Query(Parse.User);
    query.limit(limit);
    query.skip(page * limit);
    query.descending('createdAt');
    
    const users = await query.find({ useMasterKey: true });
    
    // Transformar los usuarios al formato esperado
    return {
      results: users.map(user => ({
        id: user.id,
        email: user.get('email'),
        firstName: user.get('firstName'),
        lastName: user.get('lastName'),
        birthDate: user.get('birthDate'),
        gender: user.get('gender'),
        phone: user.get('phone'),
        accessLevel: user.get('accessLevel') || 1,
        role: user.get('role'),
        isActive: user.get('isActive') !== false,
        avatarUrl: user.get('avatarUrl'),
        createdAt: user.createdAt,
        updatedAt: user.updatedAt
      })),
      total: total
    };
  } catch (error) {
    throw new Parse.Error(500, `Error al obtener usuarios: ${error.message}`);
  }
});

/**
 * Busca usuarios por email, nombre o apellido
 * Requiere permisos de administrador (accessLevel >= 4)
 */
Parse.Cloud.define('searchUsers', async (request) => {
  const currentUser = request.user;
  if (!currentUser) {
    throw new Parse.Error(403, 'Se requiere autenticación');
  }
  
  const accessLevel = currentUser.get('accessLevel');
  if (!accessLevel || accessLevel < 4) {
    throw new Parse.Error(403, 'Se requieren permisos de administrador');
  }
  
  const { criteria } = request.params;
  if (!criteria || criteria.trim().length < 2) {
    throw new Parse.Error(400, 'El criterio de búsqueda debe tener al menos 2 caracteres');
  }
  
  try {
    // Crear consultas para diferentes campos
    const emailQuery = new Parse.Query(Parse.User);
    emailQuery.contains('email', criteria);
    
    const firstNameQuery = new Parse.Query(Parse.User);
    firstNameQuery.contains('firstName', criteria);
    
    const lastNameQuery = new Parse.Query(Parse.User);
    lastNameQuery.contains('lastName', criteria);
    
    // Combinar consultas con OR
    const mainQuery = Parse.Query.or(emailQuery, firstNameQuery, lastNameQuery);
    mainQuery.limit(50);
    
    const users = await mainQuery.find({ useMasterKey: true });
    
    return users.map(user => ({
      id: user.id,
      email: user.get('email'),
      firstName: user.get('firstName'),
      lastName: user.get('lastName'),
      birthDate: user.get('birthDate'),
      gender: user.get('gender'),
      phone: user.get('phone'),
      accessLevel: user.get('accessLevel') || 1,
      avatarUrl: user.get('avatarUrl'),
      createdAt: user.createdAt,
      updatedAt: user.updatedAt
    }));
  } catch (error) {
    throw new Parse.Error(500, `Error al buscar usuarios: ${error.message}`);
  }
});

/**
 * Obtiene un usuario específico por ID
 * Requiere permisos de administrador (accessLevel >= 4)
 */
Parse.Cloud.define('getUserById', async (request) => {
  const currentUser = request.user;
  if (!currentUser) {
    throw new Parse.Error(403, 'Se requiere autenticación');
  }
  
  const accessLevel = currentUser.get('accessLevel');
  if (!accessLevel || accessLevel < 4) {
    throw new Parse.Error(403, 'Se requieren permisos de administrador');
  }
  
  const { userId } = request.params;
  if (!userId) {
    throw new Parse.Error(400, 'Se requiere el ID del usuario');
  }
  
  try {
    const query = new Parse.Query(Parse.User);
    const user = await query.get(userId, { useMasterKey: true });
    
    return {
      id: user.id,
      email: user.get('email'),
      firstName: user.get('firstName'),
      lastName: user.get('lastName'),
      birthDate: user.get('birthDate'),
      gender: user.get('gender'),
      phone: user.get('phone'),
      accessLevel: user.get('accessLevel') || 1,
      avatarUrl: user.get('avatarUrl'),
      createdAt: user.createdAt,
      updatedAt: user.updatedAt
    };
  } catch (error) {
    throw new Parse.Error(500, `Error al obtener usuario: ${error.message}`);
  }
});

/**
 * Actualiza los datos de un usuario
 * Requiere permisos de administrador (accessLevel >= 4)
 */
Parse.Cloud.define('updateUser', async (request) => {
  const currentUser = request.user;
  if (!currentUser) {
    throw new Parse.Error(403, 'Se requiere autenticación');
  }
  
  const accessLevel = currentUser.get('accessLevel');
  if (!accessLevel || accessLevel < 4) {
    throw new Parse.Error(403, 'Se requieren permisos de administrador');
  }
  
  const { userId, userData } = request.params;
  if (!userId) {
    throw new Parse.Error(400, 'Se requiere el ID del usuario');
  }
  
  if (!userData) {
    throw new Parse.Error(400, 'Se requieren los datos del usuario');
  }
  
  try {
    const query = new Parse.Query(Parse.User);
    const user = await query.get(userId, { useMasterKey: true });
    
    // Actualizar solo los campos proporcionados
    if (userData.firstName !== undefined) user.set('firstName', userData.firstName);
    if (userData.lastName !== undefined) user.set('lastName', userData.lastName);
    if (userData.email !== undefined) user.set('email', userData.email);
    if (userData.gender !== undefined) user.set('gender', userData.gender);
    if (userData.phone !== undefined) user.set('phone', userData.phone);
    if (userData.birthDate !== undefined) user.set('birthDate', userData.birthDate);
    if (userData.avatarUrl !== undefined) user.set('avatarUrl', userData.avatarUrl);
    if (userData.role !== undefined) user.set('role', userData.role);
    if (userData.isActive !== undefined) user.set('isActive', userData.isActive);

    // Guardar cambios
    await user.save(null, { useMasterKey: true });
    
    return {
      id: user.id,
      email: user.get('email'),
      firstName: user.get('firstName'),
      lastName: user.get('lastName'),
      birthDate: user.get('birthDate'),
      gender: user.get('gender'),
      phone: user.get('phone'),
      accessLevel: user.get('accessLevel') || 1,
      avatarUrl: user.get('avatarUrl'),
      createdAt: user.createdAt,
      updatedAt: user.updatedAt
    };
  } catch (error) {
    throw new Parse.Error(500, `Error al actualizar usuario: ${error.message}`);
  }
});

/**
 * Actualiza el nivel de acceso de un usuario
 * Requiere permisos de super administrador (accessLevel = 5) O acceso temporal para configuración inicial
 */
Parse.Cloud.define('updateUserAccessLevel', async (request) => {
  const currentUser = request.user;
  if (!currentUser) {
    throw new Parse.Error(403, 'Se requiere autenticación');
  }
  
  const currentAccessLevel = currentUser.get('accessLevel');
  const isTemporaryAccess = !currentAccessLevel; // Si no tiene accessLevel definido, permitir acceso temporal
  
  if (!isTemporaryAccess && currentAccessLevel < 4) {
    throw new Parse.Error(403, 'Se requieren permisos de administrador');
  }
  
  if (isTemporaryAccess) {
    console.log('⚠️ Acceso temporal concedido para configuración inicial del sistema - updateUserAccessLevel');
  }
  
  const { userId, accessLevel } = request.params;
  if (!userId) {
    throw new Parse.Error(400, 'Se requiere el ID del usuario');
  }
  
  if (accessLevel === undefined || accessLevel === null) {
    throw new Parse.Error(400, 'Se requiere el nivel de acceso');
  }
  
  // Validar que el nivel de acceso sea válido (1-5)
  if (accessLevel < 1 || accessLevel > 5) {
    throw new Parse.Error(400, 'El nivel de acceso debe estar entre 1 y 5');
  }
  
  try {
    const query = new Parse.Query(Parse.User);
    const user = await query.get(userId, { useMasterKey: true });
    
    // No permitir que se modifique su propio nivel de acceso (excepto en configuración inicial)
    if (!isTemporaryAccess && user.id === currentUser.id) {
      throw new Parse.Error(403, 'No puedes modificar tu propio nivel de acceso');
    }
    
    user.set('accessLevel', accessLevel);
    await user.save(null, { useMasterKey: true });
    
    return {
      success: true,
      message: 'Nivel de acceso actualizado correctamente',
      userId: user.id,
      newAccessLevel: accessLevel
    };
  } catch (error) {
    throw new Parse.Error(500, `Error al actualizar nivel de acceso: ${error.message}`);
  }
});

/**
 * Elimina un usuario del sistema
 * Requiere permisos de super administrador (accessLevel = 5)
 */
Parse.Cloud.define('deleteUser', async (request) => {
  const currentUser = request.user;
  if (!currentUser) {
    throw new Parse.Error(403, 'Se requiere autenticación');
  }
  
  const currentAccessLevel = currentUser.get('accessLevel');
  if (!currentAccessLevel || currentAccessLevel !== 5) {
    throw new Parse.Error(403, 'Se requieren permisos de super administrador');
  }
  
  const { userId } = request.params;
  if (!userId) {
    throw new Parse.Error(400, 'Se requiere el ID del usuario');
  }
  
  try {
    const query = new Parse.Query(Parse.User);
    const user = await query.get(userId, { useMasterKey: true });
    
    // No permitir que se elimine a sí mismo
    if (user.id === currentUser.id) {
      throw new Parse.Error(403, 'No puedes eliminarte a ti mismo');
    }
    
    await user.destroy({ useMasterKey: true });
    
    return {
      success: true,
      message: 'Usuario eliminado correctamente',
      deletedUserId: userId
    };
  } catch (error) {
    throw new Parse.Error(500, `Error al eliminar usuario: ${error.message}`);
  }
});

// ===============================================
// FUNCIÓN PARA ASIGNAR SUPER ADMIN INICIAL
// ===============================================

/**
 * Función para asignar nivel de super admin a un usuario específico
 * Esta función debe ser llamada solo una vez para configurar el primer super admin
 */
Parse.Cloud.define('setSuperAdmin', async (request) => {
  const { email, masterKey } = request.params;
  
  // Verificar que se proporcione la master key para esta operación crítica
  if (masterKey !== process.env.PARSE_MASTER_KEY) {
    throw new Parse.Error(403, 'Master key inválida');
  }
  
  if (!email) {
    throw new Parse.Error(400, 'Se requiere el email del usuario');
  }
  
  try {
    const query = new Parse.Query(Parse.User);
    query.equalTo('email', email);
    const user = await query.first({ useMasterKey: true });
    
    if (!user) {
      throw new Parse.Error(404, 'Usuario no encontrado');
    }
    
    user.set('accessLevel', 5); // Super Admin
    await user.save(null, { useMasterKey: true });
    
    return {
      success: true,
      message: `Usuario ${email} configurado como Super Administrador`,
      userId: user.id,
      accessLevel: 5
    };
  } catch (error) {
    throw new Parse.Error(500, `Error al configurar super admin: ${error.message}`);
  }
});

/**
 * Función de emergencia para actualizar nivel de acceso usando master key
 * SOLO para configuración inicial cuando la autenticación normal falla
 * Requiere master key en los headers de la petición
 */
Parse.Cloud.define('emergencyUpdateUserAccessLevel', async (request) => {
  const { userId, accessLevel, emergencyKey } = request.params;
  
  // Verificar clave de emergencia (debe coincidir con la master key)
  const expectedKey = process.env.PARSE_SERVER_MASTER_KEY;
  if (!emergencyKey || emergencyKey !== expectedKey) {
    throw new Parse.Error(403, 'Clave de emergencia inválida');
  }
  
  if (!userId) {
    throw new Parse.Error(400, 'Se requiere el ID del usuario');
  }
  
  if (accessLevel === undefined || accessLevel === null) {
    throw new Parse.Error(400, 'Se requiere el nivel de acceso');
  }
  
  // Validar que el nivel de acceso sea válido (1-5)
  if (accessLevel < 1 || accessLevel > 5) {
    throw new Parse.Error(400, 'El nivel de acceso debe estar entre 1 y 5');
  }
  
  try {
    const query = new Parse.Query(Parse.User);
    const user = await query.get(userId, { useMasterKey: true });
    
    user.set('accessLevel', accessLevel);
    await user.save(null, { useMasterKey: true });
    
    console.log(`🚨 FUNCIÓN DE EMERGENCIA: Usuario ${user.get('email')} actualizado a nivel ${accessLevel}`);
    
    return {
      success: true,
      message: 'Nivel de acceso actualizado correctamente (modo emergencia)',
      userId: user.id,
      newAccessLevel: accessLevel,
      mode: 'emergency'
    };
  } catch (error) {
    console.error('Error en función de emergencia:', error);
    throw new Parse.Error(500, `Error al actualizar usuario: ${error.message}`);
  }
});

console.log('✅ Cloud code cargado correctamente con funciones de administración de usuarios');

// ===============================================
// CLASE PACIENTE — REGISTRO ESTUDIO MRI-US
// ===============================================

const SITIOS_VALIDOS      = ['Tibia', 'Radio', 'Tibia+Radio'];
const SEXOS_VALIDOS       = ['M', 'F'];
const DEPORTES_VALIDOS    = ['Sedentario', 'Leve', 'Moderado', 'Intenso'];
const CONDICIONES_VALIDAS = ['Diabetes', 'Hipertension', 'Osteoporosis', 'Osteopenia', 'Alergia', 'Ninguna'];

// ── Definiciones de campos (clase CampoPaciente) — cache 60 s ──────────────
// La obligatoriedad del nucleo y la validacion de campos_extra son data-driven
// (runbook campos-dinamicos, Etapa 4). El cache evita una query por cada save.
let _camposPacienteCache = { t: 0, defs: null };

async function getCamposPacienteDefs() {
  const now = Date.now();
  if (_camposPacienteCache.defs && (now - _camposPacienteCache.t) < 60000) {
    return _camposPacienteCache.defs;
  }
  const q = new Parse.Query('CampoPaciente');
  q.limit(500);
  const defs = await q.find({ useMasterKey: true });
  _camposPacienteCache = { t: now, defs };
  return defs;
}

// Lista de respaldo si la clase CampoPaciente aun no fue sembrada
const REQUIRED_FALLBACK = [
  'sitio_anatomico', 'sexo', 'edad', 'peso_kg', 'talla_cm', 'nivel_deporte',
  'dias_ejercicio_semana', 'horas_ejercicio_dia', 'condicion_riesgo', 'fecha_adquisicion'
];

function _presente(v) {
  return v !== undefined && v !== null;
}

function validarCamposExtra(extra, defs, esMigracion = false) {
  if (!extra || typeof extra !== 'object' || Array.isArray(extra)) {
    throw new Parse.Error(Parse.Error.VALIDATION_ERROR, 'campos_extra debe ser un objeto');
  }
  const dinamicas = new Map(
    defs.filter(d => d.get('storage') === 'campos_extra')
        .map(d => [d.get('field_key'), d])
  );
  for (const [k, v] of Object.entries(extra)) {
    const d = dinamicas.get(k);
    if (!d) {
      throw new Parse.Error(Parse.Error.VALIDATION_ERROR,
        `campos_extra: '${k}' no tiene definicion dinamica`);
    }
    if (!d.get('activo')) {
      throw new Parse.Error(Parse.Error.VALIDATION_ERROR,
        `campos_extra: '${k}' esta desactivado`);
    }
    if (v === null) continue;
    const tipo = d.get('tipo_campo');
    if (tipo === 'numero') {
      if (typeof v !== 'number') {
        throw new Parse.Error(Parse.Error.VALIDATION_ERROR, `campos_extra: '${k}' debe ser numero`);
      }
      const min = d.get('min'), max = d.get('max');
      if (_presente(min) && v < min) {
        throw new Parse.Error(Parse.Error.VALIDATION_ERROR, `campos_extra: '${k}' < minimo ${min}`);
      }
      if (_presente(max) && v > max) {
        throw new Parse.Error(Parse.Error.VALIDATION_ERROR, `campos_extra: '${k}' > maximo ${max}`);
      }
    } else if (tipo === 'texto') {
      if (typeof v !== 'string') {
        throw new Parse.Error(Parse.Error.VALIDATION_ERROR, `campos_extra: '${k}' debe ser texto`);
      }
    } else if (tipo === 'select') {
      if (!(d.get('opciones') || []).includes(v)) {
        throw new Parse.Error(Parse.Error.VALIDATION_ERROR, `campos_extra: '${k}' fuera de opciones`);
      }
    } else if (tipo === 'multiselect') {
      const ops = d.get('opciones') || [];
      if (!Array.isArray(v) || !v.every(x => ops.includes(x))) {
        throw new Parse.Error(Parse.Error.VALIDATION_ERROR, `campos_extra: '${k}' fuera de opciones`);
      }
    } else if (tipo === 'booleano') {
      if (typeof v !== 'boolean') {
        throw new Parse.Error(Parse.Error.VALIDATION_ERROR, `campos_extra: '${k}' debe ser booleano`);
      }
    } else if (tipo === 'fecha') {
      if (typeof v !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(v) || isNaN(Date.parse(v))) {
        throw new Parse.Error(Parse.Error.VALIDATION_ERROR, `campos_extra: '${k}' debe ser fecha YYYY-MM-DD`);
      }
    }
  }
  // Requeridos dinamicos (campos_extra se escribe como objeto completo).
  // En migración remota→local no se exigen: el registro de la web trae los
  // campos que tenga (ver beforeSave).
  if (!esMigracion) {
    for (const d of dinamicas.values()) {
      if (d.get('activo') && d.get('requerido') && !_presente(extra[d.get('field_key')])) {
        throw new Parse.Error(Parse.Error.VALIDATION_ERROR,
          `campos_extra: '${d.get('field_key')}' es requerido`);
      }
    }
  }
}

/**
 * Validacion antes de guardar un objeto Paciente.
 * - Obligatoriedad del nucleo: data-driven (defs activas de CampoPaciente);
 *   solo en creacion — los updates son parciales.
 * - Enumeraciones/rangos del nucleo: solo si el valor viene presente
 *   (un campo nucleo desactivado puede faltar sin romper el save).
 * - campos_extra: defensa en profundidad contra las defs dinamicas.
 * - IMC: precision COMPLETA (el redondeo es solo visual — runbook §1.2-bis).
 */
Parse.Cloud.beforeSave('Paciente', async (request) => {
  const obj = request.object;
  const original = request.original || null;
  const efectivo = (campo) => {
    const v = obj.get(campo);
    return v !== undefined ? v : (original ? original.get(campo) : undefined);
  };

  // ── Migración remota→local (2026-09-21) ───────────────────────────────────
  // El registro viene de la plataforma web (Vercel/Neon), que sólo exige
  // sitio/sexo/edad: exigir aquí los requeridos del alta local mataba la
  // migración con un 500 y el paciente nunca llegaba a Mongo. El flag lo manda
  // la API SOLO en migración y se quita antes de guardar (nunca se persiste).
  const esMigracion = obj.get('migracion_remota') === true;
  obj.unset('migracion_remota');

  // ── Definiciones (tolerante a fallo: la API ya valido) ───────────────────
  let defs = [];
  try {
    defs = await getCamposPacienteDefs();
  } catch (e) {
    console.warn('beforeSave Paciente: no se pudieron leer defs CampoPaciente:', e.message);
  }

  // ── Requeridos del nucleo — solo en creacion, data-driven ────────────────
  if (obj.isNew() && !esMigracion) {
    const requeridos = defs.length > 0
      ? defs.filter(d => d.get('es_nucleo') && d.get('activo') && d.get('requerido')
                         && !['codigo_estudio', 'imc'].includes(d.get('field_key')))
            .map(d => d.get('field_key'))
      : REQUIRED_FALLBACK;
    for (const field of requeridos) {
      if (!_presente(obj.get(field))) {
        throw new Parse.Error(Parse.Error.VALIDATION_ERROR, `Campo requerido faltante: ${field}`);
      }
    }
  }

  // ── Enumeraciones (solo si el valor esta presente) ───────────────────────
  const sitio = obj.get('sitio_anatomico');
  if (_presente(sitio) && !SITIOS_VALIDOS.includes(sitio)) {
    throw new Parse.Error(Parse.Error.VALIDATION_ERROR,
      `sitio_anatomico invalido. Debe ser uno de: ${SITIOS_VALIDOS.join(', ')}`);
  }
  const sexo = obj.get('sexo');
  if (_presente(sexo) && !SEXOS_VALIDOS.includes(sexo)) {
    throw new Parse.Error(Parse.Error.VALIDATION_ERROR,
      `sexo invalido. Debe ser 'M' o 'F'`);
  }
  const deporte = obj.get('nivel_deporte');
  if (_presente(deporte) && !DEPORTES_VALIDOS.includes(deporte)) {
    throw new Parse.Error(Parse.Error.VALIDATION_ERROR,
      `nivel_deporte invalido. Debe ser uno de: ${DEPORTES_VALIDOS.join(', ')}`);
  }

  // ── condicion_riesgo (solo si presente) ──────────────────────────────────
  // Un array VACÍO cuenta como ausente: los pacientes migrados de la web lo
  // traen así (allí las condiciones no se exigen) y sin esto su edición
  // posterior rebotaba aquí por siempre (update reenvía el doc completo).
  const condiciones = obj.get('condicion_riesgo');
  const condicionesVacias = Array.isArray(condiciones) && condiciones.length === 0;
  if (_presente(condiciones) && !condicionesVacias) {
    if (!Array.isArray(condiciones) || condiciones.length === 0) {
      throw new Parse.Error(Parse.Error.VALIDATION_ERROR,
        'condicion_riesgo debe ser un array no vacio');
    }
    for (const c of condiciones) {
      if (!CONDICIONES_VALIDAS.includes(c)) {
        throw new Parse.Error(Parse.Error.VALIDATION_ERROR,
          `condicion_riesgo valor invalido: '${c}'. Debe ser uno de: ${CONDICIONES_VALIDAS.join(', ')}`);
      }
    }
    if (condiciones.includes('Ninguna') && condiciones.length > 1) {
      throw new Parse.Error(Parse.Error.VALIDATION_ERROR,
        "'Ninguna' no puede combinarse con otras condiciones de riesgo");
    }
  }

  // ── Rangos numericos (solo si presentes) ─────────────────────────────────
  const edad = obj.get('edad');
  if (_presente(edad) && (!Number.isInteger(edad) || edad < 20 || edad > 100)) {
    throw new Parse.Error(Parse.Error.VALIDATION_ERROR,
      'edad debe ser un entero entre 20 y 100');
  }
  const dias = obj.get('dias_ejercicio_semana');
  if (_presente(dias) && (!Number.isInteger(dias) || dias < 0 || dias > 7)) {
    throw new Parse.Error(Parse.Error.VALIDATION_ERROR,
      'dias_ejercicio_semana debe ser un entero entre 0 y 7');
  }
  const pesoKg = obj.get('peso_kg');
  if (_presente(pesoKg) && (typeof pesoKg !== 'number' || pesoKg <= 0 || pesoKg > 300)) {
    throw new Parse.Error(Parse.Error.VALIDATION_ERROR,
      'peso_kg debe ser un numero positivo menor a 300');
  }
  const tallaCm = obj.get('talla_cm');
  if (_presente(tallaCm) && (typeof tallaCm !== 'number' || tallaCm <= 0 || tallaCm > 250)) {
    throw new Parse.Error(Parse.Error.VALIDATION_ERROR,
      'talla_cm debe ser un numero positivo menor a 250');
  }
  const frax = obj.get('frax_score');
  if (_presente(frax) && (typeof frax !== 'number' || frax < 0 || frax > 100)) {
    throw new Parse.Error(Parse.Error.VALIDATION_ERROR,
      'frax_score debe estar entre 0 y 100');
  }

  // ── campos_extra: defensa en profundidad ─────────────────────────────────
  const extra = obj.get('campos_extra');
  if (_presente(extra) && defs.length > 0) {
    validarCamposExtra(extra, defs, esMigracion);
  }

  // ── IMC: precision completa (updates parciales usan el valor original) ───
  const pesoEf  = efectivo('peso_kg');
  const tallaEf = efectivo('talla_cm');
  if (_presente(pesoEf) && _presente(tallaEf) && tallaEf > 0) {
    obj.set('imc', pesoEf / Math.pow(tallaEf / 100, 2));
  }

  // ── codigo_estudio: solo validar en creacion (isNew) ─────────────────────
  if (obj.isNew()) {
    const codigoEstudio = obj.get('codigo_estudio');
    if (!codigoEstudio || typeof codigoEstudio !== 'string' || codigoEstudio.length < 8) {
      throw new Parse.Error(Parse.Error.VALIDATION_ERROR,
        'codigo_estudio invalido. Debe ser un UUID valido.');
    }
  }
});

/**
 * Lista los pacientes registrados (paginado).
 * Requiere autenticacion (accessLevel >= 2).
 */
Parse.Cloud.define('listPacientes', async (request) => {
  const currentUser = request.user;
  if (!currentUser) {
    throw new Parse.Error(403, 'Se requiere autenticacion');
  }

  const { limit = 50, skip = 0 } = request.params;

  const query = new Parse.Query('Paciente');
  query.limit(limit);
  query.skip(skip);
  query.descending('createdAt');
  query.withCount();

  const { results, count } = await query.find({ useMasterKey: true });

  return {
    total: count,
    pacientes: results.map(p => p.toJSON())
  };
});

/**
 * Obtiene un paciente por objectId.
 */
Parse.Cloud.define('getPaciente', async (request) => {
  const currentUser = request.user;
  if (!currentUser) {
    throw new Parse.Error(403, 'Se requiere autenticacion');
  }

  const { objectId } = request.params;
  if (!objectId) {
    throw new Parse.Error(400, 'Se requiere objectId');
  }

  const query = new Parse.Query('Paciente');
  const paciente = await query.get(objectId, { useMasterKey: true });
  return paciente.toJSON();
});

console.log('✅ Clase Paciente registrada con BeforeSave y Cloud Functions');

// ── CLASE ESTUDIO ─────────────────────────────────────────────────────────────

const ESTADOS_ESTUDIO = ['pendiente','reconstruyendo','completado','error'];

Parse.Cloud.beforeSave('Estudio', (request) => {
  const obj = request.object;
  const required = ['codigo_estudio','paciente_id','fecha_carga','archivos_dat','archivo_npz','ruta_relativa','estado'];
  for (const f of required) {
    if (obj.get(f) === undefined || obj.get(f) === null)
      throw new Parse.Error(Parse.Error.VALIDATION_ERROR, `Campo requerido: ${f}`);
  }
  const estado = obj.get('estado');
  if (!ESTADOS_ESTUDIO.includes(estado))
    throw new Parse.Error(Parse.Error.VALIDATION_ERROR, `Estado invalido: ${estado}`);
});

Parse.Cloud.define('listEstudios', async (request) => {
  const currentUser = request.user;
  if (!currentUser) throw new Parse.Error(403, 'Se requiere autenticacion');
  const { pacienteId, limit = 50 } = request.params;
  const query = new Parse.Query('Estudio');
  if (pacienteId) query.equalTo('paciente_id', pacienteId);
  query.limit(limit);
  query.descending('createdAt');
  query.withCount();
  const { results, count } = await query.find({ useMasterKey: true });
  return { total: count, estudios: results.map(e => e.toJSON()) };
});

// ===============================================
// FUNCIONES DE DASHBOARD — ESTADÍSTICAS MRI-UTE
// ===============================================

/**
 * Estadísticas agregadas de la clase Paciente.
 */
Parse.Cloud.define('getDashboardPatientStats', async () => {
  try {
    const query = new Parse.Query('Paciente');
    query.limit(10000);
    const results = await query.find({ useMasterKey: true });

    if (results.length === 0) {
      return {
        total_pacientes: 0,
        por_sexo: {},
        por_sitio: {},
        por_deporte: {},
        por_condicion_riesgo: {},
        porcentaje_farmaco: 0,
        edad_media: 0,
        edad_min: 0,
        edad_max: 0,
        imc_medio: 0,
        frax_medio: 0,
        frax_n: 0,
        adquisiciones_por_mes: []
      };
    }

    const total = results.length;
    const porSexo = {};
    // PRD 15 fix (2026-11-11): «Por Sitio Anatomico» leía el sitio
    // DECLARADO del registro (Paciente.sitio_anatomico), que hoy es
    // 'Tibia' en los 22 sujetos — un campo genérico de ficha, no dónde se
    // midió. El sitio REAL vive en AnalisisT2Star.sitio_anatomico (el
    // "efectivo" del M7-A: tibia / peroné por análisis). El gráfico pasa
    // a mostrar SUJETOS con ≥1 análisis por sitio medido; el declarado se
    // conserva aparte (por_sitio_registro) para no perder la ficha.
    const porSitioRegistro = {};
    const porDeporte = {};
    const porCondicionRiesgo = {};
    let farmacoCount = 0;
    let edadSum = 0;
    let edadMin = Infinity;
    let edadMax = -Infinity;
    let imcSum = 0;
    let imcCount = 0;
    let fraxSum = 0;
    let fraxN = 0;
    const mesMap = {};

    for (const p of results) {
      // sexo
      const sexo = p.get('sexo');
      if (sexo) porSexo[sexo] = (porSexo[sexo] || 0) + 1;

      // sitio_anatomico del REGISTRO (ficha declarativa — va aparte)
      const sitioReg = p.get('sitio_anatomico');
      if (sitioReg) porSitioRegistro[sitioReg] = (porSitioRegistro[sitioReg] || 0) + 1;

      // nivel_deporte
      const deporte = p.get('nivel_deporte');
      if (deporte) porDeporte[deporte] = (porDeporte[deporte] || 0) + 1;

      // condicion_riesgo (array)
      const condiciones = p.get('condicion_riesgo');
      if (Array.isArray(condiciones)) {
        for (const c of condiciones) {
          porCondicionRiesgo[c] = (porCondicionRiesgo[c] || 0) + 1;
        }
      }

      // toma_farmaco
      if (p.get('toma_farmaco') === true) farmacoCount++;

      // edad
      const edad = p.get('edad');
      if (typeof edad === 'number') {
        edadSum += edad;
        if (edad < edadMin) edadMin = edad;
        if (edad > edadMax) edadMax = edad;
      }

      // imc
      const imc = p.get('imc');
      if (typeof imc === 'number') {
        imcSum += imc;
        imcCount++;
      }

      // frax_score
      const frax = p.get('frax_score');
      if (frax !== undefined && frax !== null && typeof frax === 'number') {
        fraxSum += frax;
        fraxN++;
      }

      // fecha_adquisicion agrupada por YYYY-MM
      const fecha = p.get('fecha_adquisicion');
      if (fecha) {
        let d;
        if (fecha instanceof Date) {
          d = fecha;
        } else if (fecha.iso) {
          d = new Date(fecha.iso);
        } else {
          d = new Date(fecha);
        }
        if (!isNaN(d.getTime())) {
          const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
          mesMap[key] = (mesMap[key] || 0) + 1;
        }
      }
    }

    const adquisicionesPorMes = Object.keys(mesMap)
      .sort()
      .map(mes => ({ mes, n: mesMap[mes] }));

    // ── Sitio MEDIDO por sujeto: desde AnalisisT2Star.sitio_anatomico ──
    // Un sujeto medido en tibia Y peroné cuenta en ambos (son sus
    // mediciones de verdad). Análisis sin sitio (previos al M7-A) no
    // aportan; un sujeto que sólo tenga análisis sin sitio cae al
    // declarado del registro — mejor la ficha que la nada.
    const porSitio = {};
    const sujetoSitios = {};                       // codigo (sin HHMMSS_) → Set
    try {
      const qA = new Parse.Query('AnalisisT2Star');
      qA.limit(10000);
      qA.select('paciente_id', 'sitio_anatomico');
      const analisis = await qA.find({ useMasterKey: true });
      for (const a of analisis) {
        // El análisis guarda 'HHMMSS_<codigo>' y el registro indexa por
        // '<codigo>' — mismo join que el export masivo (_PREFIJO_HORA_RE).
        const pid = String(a.get('paciente_id') || '').replace(/^\d{6}_/, '');
        const sitio = a.get('sitio_anatomico');
        if (!pid || !sitio) continue;
        if (!sujetoSitios[pid]) sujetoSitios[pid] = new Set();
        sujetoSitios[pid].add(String(sitio).toLowerCase());
      }
    } catch (e) {
      console.error('getDashboardPatientStats (sitios medidos):', e);
    }
    const sujetosConSitio = new Set(Object.keys(sujetoSitios));
    for (const sitios of Object.values(sujetoSitios)) {
      for (const s of sitios) porSitio[s] = (porSitio[s] || 0) + 1;
    }
    // Pacientes sin ningún sitio medido → su sitio declarado.
    for (const p of results) {
      const pid = p.get('codigo_estudio') || p.get('paciente_id');
      if (pid && !sujetosConSitio.has(pid)) {
        const sitioReg = p.get('sitio_anatomico');
        if (sitioReg) porSitio[String(sitioReg).toLowerCase()] =
          (porSitio[String(sitioReg).toLowerCase()] || 0) + 1;
      }
    }

    return {
      total_pacientes: total,
      por_sexo: porSexo,
      por_sitio: porSitio,
      por_sitio_registro: porSitioRegistro,
      por_deporte: porDeporte,
      por_condicion_riesgo: porCondicionRiesgo,
      porcentaje_farmaco: total > 0 ? Math.round((farmacoCount / total) * 10000) / 100 : 0,
      edad_media: total > 0 ? Math.round((edadSum / total) * 100) / 100 : 0,
      edad_min: edadMin === Infinity ? 0 : edadMin,
      edad_max: edadMax === -Infinity ? 0 : edadMax,
      imc_medio: imcCount > 0 ? Math.round((imcSum / imcCount) * 100) / 100 : 0,
      frax_medio: fraxN > 0 ? Math.round((fraxSum / fraxN) * 100) / 100 : 0,
      frax_n: fraxN,
      adquisiciones_por_mes: adquisicionesPorMes
    };
  } catch (error) {
    console.error('getDashboardPatientStats error:', error);
    return {
      total_pacientes: 0, por_sexo: {}, por_sitio: {}, por_deporte: {},
      por_condicion_riesgo: {}, porcentaje_farmaco: 0, edad_media: 0,
      edad_min: 0, edad_max: 0, imc_medio: 0, frax_medio: 0, frax_n: 0,
      adquisiciones_por_mes: []
    };
  }
});

/**
 * Estadísticas agregadas de la clase Estudio.
 */
Parse.Cloud.define('getDashboardStudyStats', async () => {
  try {
    const query = new Parse.Query('Estudio');
    query.limit(10000);
    const results = await query.find({ useMasterKey: true });

    if (results.length === 0) {
      return {
        total_estudios: 0,
        por_estado: {},
        estudios_por_mes: [],
        media_echos_por_estudio: 0,
        tasa_error: 0
      };
    }

    const total = results.length;
    const porEstado = {};
    const mesMap = {};
    let echosSum = 0;
    let errorCount = 0;

    for (const e of results) {
      // estado
      const estado = e.get('estado');
      if (estado) {
        porEstado[estado] = (porEstado[estado] || 0) + 1;
        if (estado === 'error') errorCount++;
      }

      // archivos_dat length
      const archivos = e.get('archivos_dat');
      if (Array.isArray(archivos)) {
        echosSum += archivos.length;
      }

      // fecha_carga agrupada por YYYY-MM
      const fecha = e.get('fecha_carga');
      if (fecha) {
        let d;
        if (fecha instanceof Date) {
          d = fecha;
        } else if (fecha.iso) {
          d = new Date(fecha.iso);
        } else {
          d = new Date(fecha);
        }
        if (!isNaN(d.getTime())) {
          const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
          mesMap[key] = (mesMap[key] || 0) + 1;
        }
      }
    }

    const estudiosPorMes = Object.keys(mesMap)
      .sort()
      .map(mes => ({ mes, n: mesMap[mes] }));

    return {
      total_estudios: total,
      por_estado: porEstado,
      estudios_por_mes: estudiosPorMes,
      media_echos_por_estudio: total > 0 ? Math.round((echosSum / total) * 100) / 100 : 0,
      tasa_error: total > 0 ? Math.round((errorCount / total) * 10000) / 100 : 0
    };
  } catch (error) {
    console.error('getDashboardStudyStats error:', error);
    return {
      total_estudios: 0, por_estado: {}, estudios_por_mes: [],
      media_echos_por_estudio: 0, tasa_error: 0
    };
  }
});

/**
 * Estadísticas agregadas de la clase AnalisisT2Star.
 *
 * PRD 15 (2026-11-11): las medias ya no promedian TODO. Cada documento se
 * clasifica en ORIGINAL / RECALCULO (analysis_id 't2r_*': duplicado del
 * masivo con otros priors) / BANCO (paciente 'SIM-*': sujetos sintéticos),
 * y los agregados científicos (medias/SD, por_sitio, por_modelo,
 * por_algoritmo, convergencia) se calculan SOLO sobre originales no-SIM
 * con fiable !== false — un ajuste con parámetros en tope devuelve el
 * LÍMITE del espacio de búsqueda, no una medida, y promediarlo contamina
 * la media (así nació el «BW 4043 µs Fuera de rango»). Los excluidos se
 * reportan aparte (n_recalculos, n_banco, n_no_fiable) para que la UI
 * pueda decir sobre QUÉ n está cada número. Los docs previos a la feature
 * de fiabilidad viajan con fiable indefinido: cuentan como no marcados
 * (n_sin_evaluar), nunca como no fiables.
 */
Parse.Cloud.define('getDashboardT2Stats', async () => {
  const VACIO = () => ({
    total_analisis: 0, convergidos: 0, porcentaje_convergencia: 0,
    t2_bw_media: 0, t2_bw_sd: 0, t2_pw_media: 0, t2_pw_sd: 0,
    t2_bm_media: 0, t2_bm_sd: 0, t2_mono_media: 0, t2_mono_sd: 0,
    fraccion_bw_media: 0, fraccion_pw_media: 0, fraccion_bm_media: 0,
    r2_medio: 0, rmse_medio: 0,
    por_algoritmo: {}, por_modelo: {}, por_sitio: {},
    n_recalculos: 0, n_banco: 0, n_fiable: 0, n_no_fiable: 0,
    n_sin_evaluar: 0, fiables_pct: 0, por_recomendado: {},
    n_sin_veredicto: 0, n_pool_podado: 0, n_usados: 0
  });
  try {
    const query = new Parse.Query('AnalisisT2Star');
    query.limit(10000);
    const results = await query.find({ useMasterKey: true });

    if (results.length === 0) return VACIO();

    // ── Clasificación: qué cuenta para la ciencia y qué se reporta aparte ──
    const esRecalculo = (a) => String(a.get('analysis_id') || '').startsWith('t2r_');
    const esBanco = (a) => String(a.get('paciente_id') || '').startsWith('SIM-');

    let nRecalculos = 0, nBanco = 0, nNoFiable = 0, nSinEvaluar = 0;
    const usados = [];

    for (const a of results) {
      if (esRecalculo(a)) { nRecalculos++; continue; }
      if (esBanco(a)) { nBanco++; continue; }
      const fiable = a.get('fiable');
      if (fiable === false) { nNoFiable++; continue; }
      if (fiable === undefined || fiable === null) nSinEvaluar++;
      usados.push(a);
    }

    // ── Veredicto AICc y poda: sobre TODOS los originales no-SIM (el
    //    veredicto es una propiedad del análisis, no de su fiabilidad) ──
    const porRecomendado = {};
    let nSinVeredicto = 0, nPoolPodado = 0;
    for (const a of results) {
      if (esRecalculo(a) || esBanco(a)) continue;
      const rec = a.get('modelo_recomendado');
      if (rec) porRecomendado[rec] = (porRecomendado[rec] || 0) + 1;
      else nSinVeredicto++;
      if ((a.get('pool_podado') || []).length > 0) nPoolPodado++;
    }

    const total = usados.length;
    let convergidos = 0;
    const t2bw = [], t2pw = [], t2bm = [], t2mono = [];
    const fracBw = [], fracPw = [], fracBm = [];
    const r2Vals = [];
    const porAlgoritmo = {};
    const porModelo = {};
    const sitioMap = {};

    for (const a of usados) {
      if (a.get('converged') === true) convergidos++;

      const pushNum = (arr, val) => {
        if (val !== undefined && val !== null && typeof val === 'number' && isFinite(val)) arr.push(val);
      };

      pushNum(t2bw, a.get('t2_bw_us'));
      pushNum(t2pw, a.get('t2_pw_us'));
      pushNum(t2bm, a.get('t2_bm_us'));
      pushNum(t2mono, a.get('t2_mono_us'));
      pushNum(fracBw, a.get('fraccion_bw'));
      pushNum(fracPw, a.get('fraccion_pw'));
      pushNum(fracBm, a.get('fraccion_bm'));
      pushNum(r2Vals, a.get('r2_ajuste'));

      const algo = a.get('algoritmo');
      if (algo) porAlgoritmo[algo] = (porAlgoritmo[algo] || 0) + 1;

      const modelo = a.get('modelo_principal');
      if (modelo) porModelo[modelo] = (porModelo[modelo] || 0) + 1;

      const sitio = a.get('sitio_anatomico');
      if (sitio) {
        if (!sitioMap[sitio]) sitioMap[sitio] = { sumBw: 0, sumPw: 0, nBw: 0, nPw: 0 };
        const bw = a.get('t2_bw_us');
        const pw = a.get('t2_pw_us');
        if (typeof bw === 'number' && isFinite(bw)) { sitioMap[sitio].sumBw += bw; sitioMap[sitio].nBw++; }
        if (typeof pw === 'number' && isFinite(pw)) { sitioMap[sitio].sumPw += pw; sitioMap[sitio].nPw++; }
      }
    }

    const mean = (arr) => arr.length > 0 ? arr.reduce((a, b) => a + b, 0) / arr.length : 0;
    const sd = (arr) => {
      if (arr.length < 2) return 0;
      const m = mean(arr);
      const variance = arr.reduce((sum, v) => sum + Math.pow(v - m, 2), 0) / (arr.length - 1);
      return Math.sqrt(variance);
    };
    const round2 = (v) => Math.round(v * 100) / 100;

    const porSitio = {};
    for (const [sitio, data] of Object.entries(sitioMap)) {
      porSitio[sitio] = {
        t2_bw_media: data.nBw > 0 ? round2(data.sumBw / data.nBw) : 0,
        t2_pw_media: data.nPw > 0 ? round2(data.sumPw / data.nPw) : 0,
        n: Math.max(data.nBw, data.nPw)
      };
    }

    // Fiabilidad sobre EVALUADOS (los previos a la feature no cuentan en
    // contra: no se comprobó, no falló). OJO: el denominador INCLUYE a los
    // no fiables que quedaron fuera de las medias — si se calculara sobre
    // `usados` (ya filtrados) daría ~100% por construcción.
    const nFiable = usados.filter((a) => a.get('fiable') === true).length;
    const nEvaluados = nFiable + nNoFiable;

    return {
      total_analisis: total,
      convergidos,
      porcentaje_convergencia: total > 0 ? round2((convergidos / total) * 100) : 0,
      t2_bw_media: round2(mean(t2bw)),
      t2_bw_sd: round2(sd(t2bw)),
      t2_pw_media: round2(mean(t2pw)),
      t2_pw_sd: round2(sd(t2pw)),
      t2_bm_media: round2(mean(t2bm)),
      t2_bm_sd: round2(sd(t2bm)),
      t2_mono_media: round2(mean(t2mono)),
      t2_mono_sd: round2(sd(t2mono)),
      fraccion_bw_media: round2(mean(fracBw)),
      fraccion_pw_media: round2(mean(fracPw)),
      fraccion_bm_media: round2(mean(fracBm)),
      r2_medio: round2(mean(r2Vals)),
      // rmse crudo eliminado (PRD 14): ~1e-5, escala distinta por análisis.
      rmse_medio: 0,
      por_algoritmo: porAlgoritmo,
      por_modelo: porModelo,
      por_sitio: porSitio,
      // ── PRD 15: transparencia de la agregación ──
      n_usados: total,
      n_recalculos: nRecalculos,
      n_banco: nBanco,
      n_fiable: nFiable,
      n_no_fiable: nNoFiable,
      n_sin_evaluar: nSinEvaluar,
      fiables_pct: nEvaluados > 0 ? round2((nFiable / nEvaluados) * 100) : 0,
      por_recomendado: porRecomendado,
      n_sin_veredicto: nSinVeredicto,
      n_pool_podado: nPoolPodado
    };
  } catch (error) {
    console.error('getDashboardT2Stats error:', error);
    return VACIO();
  }
});

console.log('✅ Funciones de Dashboard MRI-UTE registradas');;
// The browser cannot supply a path, shell command or migration parameters.
Parse.Cloud.define('openProjectStorage', async ({ user }) => {
  if (!user || !(Number(user.get('accessLevel')) >= 4)) {
    throw new Parse.Error(119, 'Administrator required');
  }
  const fs = require('node:fs/promises');
  const dir = '/mri-control';
  const stamp = await fs.stat(dir + '/launcher').catch(() => null);
  if (!stamp || Math.abs(Date.now() - stamp.mtimeMs) > 30000) return { available: false };
  await fs.writeFile(dir + '/select', 'request', { flag: 'wx' }).catch(e => {
    if (e.code !== 'EEXIST') throw e;
  });
  return { available: true };
});
