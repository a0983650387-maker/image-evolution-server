// ImageEvolutionClient.pde — Processing 4
// Polls the Render server for new audience images, downloads them (with the
// API key header when one is set), saves a local copy under data/incoming/,
// then acks so they are not downloaded again.
// Replace SERVER with your Render URL after deployment, and set API_KEY to
// the same value as the Render environment variable (or leave both empty
// while testing).

import java.io.*;
import java.net.*;
import java.nio.file.*;

String SERVER = "https://image-evolution-server.onrender.com";
String API_KEY = "";

int lastPoll = 0;
int pollIntervalMs = 5000;
boolean polling = false;
PImage currentImage = null;
String currentName = "";
// Images that repeatedly fail to download/decode are skipped (not acked, so
// nothing is lost) instead of blocking the whole queue forever.
java.util.HashMap<Integer, Integer> failCounts = new java.util.HashMap<Integer, Integer>();

void setup() {
  size(1000, 700);
  textSize(18);
}

void draw() {
  background(20);
  if (currentImage != null) {
    imageMode(CENTER);
    float scale = min((float)width / currentImage.width, (float)height / currentImage.height);
    image(currentImage, width/2, height/2, currentImage.width * scale, currentImage.height * scale);
    fill(255);
    textAlign(LEFT, BASELINE);
    text(currentName, 20, height - 20);
  } else {
    fill(255);
    textAlign(CENTER, CENTER);
    text("Waiting for audience images...", width/2, height/2);
  }

  if (!polling && millis() - lastPoll > pollIntervalMs) {
    lastPoll = millis();
    polling = true;
    thread("pollServer");
  }
}

byte[] httpRequest(String method, String url) throws Exception {
  HttpURLConnection conn = (HttpURLConnection) new URL(url).openConnection();
  conn.setRequestMethod(method);
  conn.setConnectTimeout(10000);
  conn.setReadTimeout(30000);
  if (API_KEY.length() > 0) conn.setRequestProperty("X-API-Key", API_KEY);
  int status = conn.getResponseCode();
  InputStream in = (status >= 200 && status < 300) ? conn.getInputStream() : conn.getErrorStream();
  ByteArrayOutputStream out = new ByteArrayOutputStream();
  if (in != null) {
    byte[] buf = new byte[8192];
    int n;
    while ((n = in.read(buf)) != -1) out.write(buf, 0, n);
    in.close();
  }
  if (status < 200 || status >= 300) {
    throw new Exception("HTTP " + status + " from " + url + ": " + new String(out.toByteArray(), "UTF-8"));
  }
  return out.toByteArray();
}

void pollServer() {
  try {
    JSONObject data = parseJSONObject(new String(httpRequest("GET", SERVER + "/api/pending"), "UTF-8"));
    if (data == null) return;
    JSONArray images = data.getJSONArray("images");
    if (images == null || images.size() == 0) return;

    for (int i = 0; i < images.size(); i++) {
      JSONObject item = images.getJSONObject(i);
      int id = item.getInt("id");
      if (failCounts.containsKey(id) && failCounts.get(id) >= 3) continue;
      String filename = item.getString("filename");
      try {
        byte[] bytes = httpRequest("GET", SERVER + "/image/" + filename);
        File dir = new File(dataPath("incoming"));
        dir.mkdirs();
        File local = new File(dir, filename);
        Files.write(local.toPath(), bytes);
        PImage img = loadImage(local.getAbsolutePath());
        if (img == null || img.width <= 0) throw new Exception("could not decode " + filename);
        currentImage = img;
        currentName = filename;
        // TODO: start your evolution / mutation branch here with currentImage.
        httpRequest("POST", SERVER + "/api/ack/" + id);
        println("Downloaded and acked: " + filename);
        return; // one new image per poll; the next poll takes the next one
      } catch (Exception e) {
        int fails = failCounts.containsKey(id) ? failCounts.get(id) + 1 : 1;
        failCounts.put(id, fails);
        println("Image " + id + " (" + filename + ") failed " + fails + "x: " + e.getMessage());
        // keep going so one bad image does not block the rest of the queue
      }
    }
  } catch (Exception e) {
    println("Poll failed: " + e.getMessage());
  } finally {
    polling = false;
  }
}
