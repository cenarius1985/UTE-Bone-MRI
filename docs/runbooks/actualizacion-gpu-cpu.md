# CPU and GPU / CPU y GPU

Use the base Compose file for CPU. Add docker-compose.gpu.yml on systems with an NVIDIA runtime. Validate with docker compose config before starting. The [Windows launcher](../../windows/README.md) handles profile selection.

La detección de GPU selecciona el perfil. Para verificar la ejecución real revisa los registros del motor de cada servicio y compara una señal sintética con la referencia CPU. El cálculo de B₀ de serie usa CPU.
