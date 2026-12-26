import { describe, expect, it } from 'vitest';
import { priorsDesdePerfil } from '../src/components/admin/tricomponent/priorsProfile';
import { engineDefaults } from '../src/types/t2Engine';

describe('Perfil del motor compartido', () => {
  it('conserva perfiles antiguos sin activar el motor', () => {
    expect(priorsDesdePerfil({}).engine).toBeUndefined();
  });
  it('restaura B₀, semilla, modelo y reinicios sin alterar la banda', () => {
    const engine = {...engineDefaults, use_fieldmap:true, starts:7, seed:3};
    const p = priorsDesdePerfil({engine,t2_libre_techo_us:180000});
    expect(p.engine).toEqual(engine);
    expect(p.t2_libre_techo_us).toBe(180000);
  });
});
