[English](README.md) · [Español](README.es.md)

<div align="center">
  <h1>UTE Bone MRI</h1>
  <p><strong>From multiecho UTE acquisitions to cortical bone T2<sup>*</sup> analysis</strong></p>
  <p>Julia &nbsp; · &nbsp; CUDA.jl &nbsp; · &nbsp; MRIReco.jl &nbsp; · &nbsp; FastAPI &nbsp; · &nbsp; Next.js</p>
  <a href="https://github.com/cenarius1985/UTE-Bone-MRI/releases"><b>Windows downloads</b></a> &nbsp; · &nbsp;
  <a href="windows/README.md">Installation</a> &nbsp; · &nbsp;
  <a href="docs/PRD.md">Research roadmap</a> &nbsp; · &nbsp;
  <a href="LICENSE">MIT License</a>
</div>

> [!WARNING]
> **Research use only.** This experimental open-source software is not a medical device. Do not use it for diagnosis, treatment, or clinical decisions. Quantitative maps, fitted parameters, and AI-generated summaries require independent validation.
>
> **Solo para investigación.** No utilizar para diagnóstico, tratamiento ni decisiones clínicas.

<table>
<tr>
<td width="33%" valign="top"><b>01 &nbsp; Reconstruct</b><br><br>Inspect raw acquisitions, compare radial and Cartesian reconstructions, and retain complex phase across echoes.</td>
<td width="33%" valign="top"><b>02 &nbsp; Map</b><br><br>Align echoes, estimate B₀, and review cortical and marrow masks in a shared image space.</td>
<td width="33%" valign="top"><b>03 &nbsp; Measure</b><br><br>Reuse labeled regions, sweep continuous bands, or select clock sectors 0–7. Compare component uncertainty with joint reliability.</td>
</tr>
</table>

## Windows quick start

1. Read the [Windows guide](windows/README.md) and download the executable and checksum from [Releases](https://github.com/cenarius1985/UTE-Bone-MRI/releases).
2. On Windows 11 x64 with WSL2 enabled, choose two separate private NTFS folders for the application and the research data. Keep the data folder when removing or reinstalling the program. The installer uses Docker Engine inside a dedicated Ubuntu distribution. It detects NVIDIA support and selects the GPU profile when available.
3. Open the [local dashboard](http://localhost:5770/). Find the initial account in the generated local environment file, then change the password. Choose **EN** or **ES** on the sign-in page or navigation bar.

**Language.** The Windows launcher suggests English or Spanish on first use. Switch with **EN / ES** in the header or on the sign-in page. The browser remembers your choice. The web interface includes registration, reconstruction, segmentation, T2 maps, ROI analysis, the simulator, the test bench, reports and settings. Changing the language does not run a reconstruction.

The catalogs are bundled locally. Scientific terminology is under review. Existing notes, model responses, files, some service messages and server-generated exports can retain their original language. See [coverage and tests](docs/qa/i18n-review.md) and the [localization plan](docs/PRD-i18n.md).

**CI.** The three backend jobs use Julia 1.11.9 on CPU and Python 3.11. The workflow loads each service’s own Julia environment before running its tests. T2 maps retains its informational status.

<details>
<summary><b>Manual installation with Docker Engine and Compose v2</b></summary>

```bash
git clone https://github.com/cenarius1985/UTE-Bone-MRI.git
cd UTE-Bone-MRI
cp .env.example .env.local
```

Set unique random credentials in `.env.local`. Match both public Parse identifiers to their corresponding application and JavaScript keys. Never expose the master key to the browser. Keep the database password URL-safe and provide an initial admin password.

```bash
docker compose --env-file .env.local config --quiet
docker compose --env-file .env.local up -d --build
docker compose --env-file .env.local ps
```

For NVIDIA systems with the container runtime configured, replace the startup command with the following.

```bash
docker compose --env-file .env.local -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
```

For manual radial input, put each study in a separate subfolder of `resultados/reconstruccion_radial/data/`. Include the compatible trajectory and echo files. No participant data or model weights are supplied.

</details>

## Research workflow

| Local module | What to check |
| --- | --- |
| [UTE sequences](http://localhost:5770/admin/secuencias-ute) · [KomaMRI](http://localhost:5770/admin/koma-simulador) | Echo timing, sampling trajectory, field strength and phantom geometry. |
| [Reconstruction](http://localhost:5770/admin/reconstruccion-radial) · [Other methods](http://localhost:5770/admin/otras-reconstrucciones) | Compare CS, SENSE, RSS, M2 and experimental methods. Record the exact series and phase setting. |
| [Maps](http://localhost:5770/admin/mapas-t2) · [Segmentation](http://localhost:5770/admin/segmentacion) | Inspect alignment, B₀ coverage and water–fat separation. Separate repeated acquisitions before fitting duplicate echo times. |
| [T2* analysis](http://localhost:5770/admin/analisis-t2) | Select saved cortical, marrow and noise regions. Confirm the overlay on the chosen reconstruction before starting a batch. |
| [Test bench](http://localhost:5770/admin/banco-modelo-t2) · [Reports](http://localhost:5770/admin/reporte-t2) | Compare synthetic and observed signals, convergence, likelihood profiles and uncertainty. |

Reusing a region preserves its geometry. Signal values come from the selected reconstruction. Repeated fits of the same pixels measure sensitivity to initialization and must not be counted as independent participants. A converged fit can still have a poorly identified pore-water T2*.

### Siemens VD/VE reconstruction

For fresh VD/VE reads, MRITwixTools.jl 0.1.1 decodes the complex samples in acquisition order.
Radial scans use the last measurement. Cartesian scans use the image measurement selected
by the metadata reader. Python twixtools still reads the protocol and slice positions.
The Julia worker verifies the selected scan offsets and physical coil order.
Previously extracted arrays bypass the reader. For compatibility, set
`DIIA_TWIX_READER=native` in the reconstruction service environment and recreate it.
The existing non-joint radial fallback to Python is recorded in `rawdata_source`.

Run `docker compose exec reconstruction-api python tests-code/test_twix_reader.py`
to check synthetic signal values, orientation, repeated lines and coil IDs.
The reader test works on CPU. GPU reconstruction still requires CUDA.

## Optional AI

The [AI settings](http://localhost:5770/admin/settings/llm) accept an external Ollama or LM Studio endpoint. Save the URL, test it, then activate a model. The application works without inference. Review the destination and the information included in each prompt before sending it.

## Data and licensing

Keep credentials, participant records, raw scans, reports, database backups and private logs outside Git. Use synthetic fixtures when reporting issues. See [security guidance](SECURITY.md), the [MIT license](LICENSE) and [third-party notices](THIRD_PARTY.md).

## Storage and removal

Choose two separate locations such as `C:\Apps\UTE` and `D:\Research\UTE`. The second folder owns **resultados**, the credentials and the WSL2 disk under **.mri-us**. Put raw files under `resultados/reconstruccion_radial/data/<study>`. Container paths stay stable. The launcher translates the selected path on each startup.

1. Finish all jobs. From the installed application directory run `.\MRI-US-Docker.exe --prepare-uninstall`. It stops the application and exports a timestamped MongoDB archive to the data folder. Stop if the command fails. Verify the archive and keep an independent backup.
2. Terminate the active distribution after shutdown using `wsl --terminate NAME`. Remove only the application folder. Keep the entire data folder and its private configuration. Never run `wsl --unregister MRI-US` or `docker compose down -v` as part of ordinary removal.
3. To reinstall, choose a new application folder and the same data folder on the same machine and Windows account. Do not move a registered WSL disk. A missing drive must be reconnected. Restoration on a new machine requires a separate migration of the WSL distribution or a MongoDB restore.

For manual Compose installations, set MRI_RESULTS_ROOT to an absolute path to the resultados folder and MRI_HOST_RESULTS_ROOT to its user-facing equivalent. Manual installations retain MongoDB in a separate Docker volume. Back it up independently.

### Move existing projects

In **Administration → Project storage**, select **Change folder**. The picker opens on the Windows host. Alternatively run `.\MRI-US-Docker.exe --settings en` from the installation directory. Finish all jobs, close files, make an independent backup and select an empty local NTFS folder outside both the installation and the source.

The launcher stops writes, archives MongoDB, stops the active WSL distribution and copies the results, configuration and virtual disk. Reserve enough free space for a complete copy, including the expanded disk file. It checks SHA-256 hashes, registers the copy separately and checks Compose, mounts, database and HTTP access before committing the folder selection. Keep both drives connected until this process completes. The old data and stopped distribution remain available. Do not start both copies simultaneously.

If a copy fails, the previous selection remains active. Restart the launcher and check the original data. Never activate a destination marked `.migration-incomplete`. After a move, the active distribution name is in `.mri-us/distribution` in the selected data folder. Substitute that name for MRI-US in WSL commands. Never move the virtual disk manually. Migration of a real WSL2 installation still requires validation on a clean test machine.
