// Paste into your Canva AI site's upload code.
// Replace SERVER with your Render URL after deployment.
const SERVER = "https://image-evolution-server.onrender.com";

// iPhones often produce HEIC photos or very large files, which the server /
// Processing cannot use directly. When needed, decode in the browser and
// re-encode as a reasonably sized JPEG (this also strips EXIF/GPS metadata
// and applies the photo's rotation). Ordinary JPG/PNG files are uploaded
// untouched, so the image noise stays exactly as the audience sent it.
async function prepareImage(file) {
  const isHeic = /heic|heif/i.test(file.type) || /\.hei[cf]$/i.test(file.name);
  const tooBig = file.size > 8 * 1024 * 1024;
  if (!isHeic && !tooBig) return file;
  try {
    const bitmap = await createImageBitmap(file);
    const maxSide = 2048;
    const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.9));
    if (blob) return new File([blob], "audience-image.jpg", { type: "image/jpeg" });
  } catch (e) {
    // Browser could not decode it (some browsers cannot read HEIC);
    // fall through and let the server return a clear error message.
  }
  return file;
}

async function uploadImage(file) {
  const prepared = await prepareImage(file);
  const formData = new FormData();
  formData.append("image", prepared);

  const response = await fetch(`${SERVER}/upload`, {
    method: "POST",
    body: formData
  });

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error((data && data.message) || "上傳失敗，請再試一次。");
  }
  return data; // { ok: true, id, filename, url }
}
