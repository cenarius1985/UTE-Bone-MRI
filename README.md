[English](README.md) · [Español](README.es.md)

<div align="center">
  <h1>UTE Bone MRI</h1>
  <p><strong>From multiecho UTE acquisitions to cortical bone T2<sup>*</sup> analysis</strong></p>
  <p>Julia &nbsp; · &nbsp; CUDA.jl &nbsp; · &nbsp; MRIReco.jl &nbsp; · &nbsp; FastAPI &nbsp; · &nbsp; Next.js</p>
  <a href="https://github.com/cenarius1985/UTE-Bone-MRI/releases/tag/windows-v0.1.0-beta.4"><b>Windows downloads</b></a> &nbsp; · &nbsp;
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

[Windows x64 · Beta 4](https://github.com/cenarius1985/UTE-Bone-MRI/releases/download/windows-v0.1.0-beta.4/MRI-US-Docker.exe) · [SHA-256](https://github.com/cenarius1985/UTE-Bone-MRI/releases/download/windows-v0.1.0-beta.4/MRI-US-Docker.exe.sha256)

1. Read the [Windows guide](windows/README.md) and download the executable and checksum from [Releases](https://github.com/cenarius1985/UTE-Bone-MRI/releases/tag/windows-v0.1.0-beta.4).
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

### Siemens VD/VE reader

[MRITwixTools.jl](core/api_reconstruccion_radial/TWIX.md) reads radial and Cartesian signals in acquisition order. Python still reads metadata.

### EPI Blipped

After exporting, select **View history**. Search across all pages by filename, ID, date (YYYY-MM-DD) or protocol (e.g. `EPI 6/8`). Choose 10, 25 or 50 entries per page and expand a row to download its files.

1. Open **EPI Blipped** in Sequences or the KomaMRI simulator. Select a 32 × 32 preview or the 128 × 392 preset, then adjust slices, repetitions, geometry and timing. The export uses the displayed parameters. The sequence service saves `.seq`, `_ktraj.npz` (rad/m, seconds) and `metadata.json` in the usual dated job folder. For research only. No scanner validation has been performed.
2. Set `pfEighths` to 8 for full Fourier or 5, 6 or 7 for partial Fourier. The train omits the first positive ky lines. Zero TE or TR selects the minimum. Positive values add delays rounded up to the 10 µs raster. TI 0 disables STIR. Positive TI is measured between inversion and excitation centers. Validate fat suppression for your T1 and field conditions. The display warns at 95% of the selected slew limit (maximum 30 T/m/s).
3. Simulate and download `epi_signal.h5`. In **Other reconstructions**, upload it and run Analyze to select full Fourier or phase-constrained POCS. No external trajectory is required for uniform plateau sampling. The HDF5 signal axes are repetition, slice, acquired ky and ADC. Raw complex arrays require manual axis mapping, target Nx/Ny, descending ky and alternating kx starting positive. This path does not decode scanner EPI Twix or correct Nyquist ghosts.
4. Results use the standard reconstruction history with PNG, NumPy, DICOM and series metadata. To reproduce the synthetic test, run `test_epi_phantom.jl` from the KomaMRI test folder with an output directory argument, then run `tests-code/compare_epi.py` in the reconstruction service with that directory and `PYTHONPATH=radial-reconstruction:.`.

Send `{}` to `POST /api/koma/seq/epi-blipped` for the full protocol or `{"params":{"nRepetitions":1}}` for one TR. The ADC samples only the Gx plateau. Defaults give 504 samples over 1.26 ms with 1.90 ms echo spacing. The phase step is −1/FOV between lines. Run `julia --project=core/api_koma core/api_koma/tests-code/test_episeq.jl` with the KomaMRI dependencies installed.

### T2* strip selection

For strips, choose one ROI per sweep. Each ROI keeps its angle, two boundaries and strip count while the panel is open. Only the active ROI is submitted. Each connected region is fitted separately.

### Normalized cortical depth

For cortical layers, select one aligned reconstruction and a closed T2 Maps segmentation. Choose 1 to 20 layers and check those to analyze. C1 starts at the periosteum. The last layer ends at the endosteum. Each layer pools the entire circumference at similar relative depth. Depth is estimated as the distance to the exterior divided by the sum of the distances to the exterior and marrow in pixels. A thin layer may contain few or no pixels. More layers do not increase resolution.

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

## Marking a perpendicular on a confirmed mask

In Segmentation, open the same DICOM slice, select the confirmed mask and choose **Use mask and measure Ct.Th**. A saved measurement is restored for review when available. Choose **Draw perpendicular** and drag from outside the cortex towards the marrow. No new rectangle is required. The first crossing of the outer contour anchors a search within three pixels. The normal is fitted to the edge in physical coordinates. Cyan marks the intensity crossings on the original image. Drag length does not determine thickness.

Adjust the yellow limits and threshold. **Figure 2 · 10 smallest** keeps the location and uses a global normal with subpixel sampling for up to ten smallest valid distances between 1 and 7 mm. **Suggest segment** is optional and changes the location. Check the site, DICOM spacing, profiles and count before saving. If a stroke fails, the previous preview does not represent that stroke. PNG and PDF export do not save another measurement.

### Finding images in Segmentation

Under **Image source**, search UTE reconstructions by subject, date, folder or algorithm. For DICOM, filter by code or anatomical site, then by file name, ID or group within the selected subject. Combine terms with spaces. Searches cover every page in the list and return to the first page. Filtering and paging preserve the selection. Choose 6, 12, 24 or 48 items per page.
