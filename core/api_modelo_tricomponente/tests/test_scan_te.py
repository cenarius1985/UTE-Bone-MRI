import unittest

from app.services.scan_service import (
    ArchivoMeta, TeAsignacion, classify_files, apply_te_asignaciones, _nombre_destino, _extract_te,
)


class TestEco(unittest.TestCase):
    def test_confirmacion(self):
        for name, te in [("UTE2DCS_TE20us_TE00030.dat", 30), ("UTE2DCS_TE50us.dat", 60),
                         ("UTE2DCS_TE00050.dat", 60), ("sin_eco.dat", 12200)]:
            scan = classify_files([ArchivoMeta(nombre=n, tamano_bytes=10)
                                   for n in (name, "ktraj_data.npz")])
            self.assertTrue(scan.archivos_dat[0].te_faltante)
            result, errors = apply_te_asignaciones(scan, [
                TeAsignacion(nombre_original=name, te_us=te)])
            self.assertFalse(errors)
            dest = result.archivos_dat[0].nombre_destino
            self.assertTrue(dest.endswith(f"_TE{te}us_TE{te:05d}.dat"))
            self.assertEqual(_extract_te(dest), te)
            self.assertEqual(_nombre_destino(dest, te), dest)

    def test_otros_protocolos(self):
        for name, te in [("otro_TE50us.dat", 50), ("UTE2DCS_TE500us.dat", 500),
                         ("UTE2DCS_TE12.2ms.dat", 12200)]:
            self.assertEqual(_extract_te(name), te)
            self.assertEqual(_extract_te(_nombre_destino(name, te)), te)


if __name__ == "__main__":
    unittest.main()
