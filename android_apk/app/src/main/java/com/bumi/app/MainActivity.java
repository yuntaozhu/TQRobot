package com.bumi.app;

import android.app.Activity;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.WindowManager;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.LinearLayout;
import android.widget.Button;
import android.graphics.Color;
import android.content.Intent;
import java.net.HttpURLConnection;
import java.net.URL;

public class MainActivity extends Activity {

    private WebView webView;
    private TextView statusText;
    private ProgressBar progressBar;
    private LinearLayout statusBar;
    private Handler handler = new Handler(Looper.getMainLooper());
    private Runnable pollRunnable;
    private int retryCount = 0;
    private static final int MAX_RETRIES = 60;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#0a0a14"));

        // Status bar
        statusBar = new LinearLayout(this);
        statusBar.setOrientation(LinearLayout.HORIZONTAL);
        statusBar.setPadding(16, 16, 16, 8);

        progressBar = new ProgressBar(this);
        progressBar.setIndeterminate(true);
        progressBar.getIndeterminateDrawable().setColorFilter(
            Color.parseColor("#4fc3f7"), android.graphics.PorterDuff.Mode.SRC_IN);
        statusBar.addView(progressBar);

        statusText = new TextView(this);
        statusText.setText("Starting Bumi...");
        statusText.setTextColor(Color.parseColor("#4fc3f7"));
        statusText.setTextSize(12);
        LinearLayout.LayoutParams statusLp = new LinearLayout.LayoutParams(
            0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f);
        statusText.setLayoutParams(statusLp);
        statusBar.addView(statusText);
        root.addView(statusBar);

        // WebView
        webView = new WebView(this);
        LinearLayout.LayoutParams wvParams = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT,
            LinearLayout.LayoutParams.MATCH_PARENT, 1f);
        webView.setLayoutParams(wvParams);
        WebSettings s = webView.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView v, String url) {
                progressBar.setVisibility(android.view.View.GONE);
            }
            @Override
            public void onReceivedError(WebView v, int code, String desc, String url) {
                // retry handled by poller
            }
        });
        webView.setWebChromeClient(new WebChromeClient());
        root.addView(webView);

        // Bottom bar: start/retry button
        LinearLayout bottom = new LinearLayout(this);
        bottom.setPadding(8, 4, 8, 12);
        bottom.setOrientation(LinearLayout.VERTICAL);

        Button btn = new Button(this);
        btn.setText("Start Termux Server");
        btn.setTextColor(Color.WHITE);
        btn.setBackgroundColor(Color.parseColor("#1976d2"));
        btn.setOnClickListener(new android.view.View.OnClickListener() {
            @Override
            public void onClick(android.view.View v) {
            statusText.setText("Starting...");
            statusText.setTextColor(Color.parseColor("#4fc3f7"));
            progressBar.setVisibility(android.view.View.VISIBLE);
            startServer();
            }
        });
        bottom.addView(btn);
        root.addView(bottom);

        setContentView(root);
        startPoll();
    }

    private void startServer() {
        // Launch Termux with RunCommandService
        try {
            Intent i = new Intent("com.termux.RUN_COMMAND");
            i.setClassName("com.termux", "com.termux.app.RunCommandService");
            i.putExtra("com.termux.RUN_COMMAND_PATH",
                "/data/data/com.termux/files/home/bumi_app/phone.py");
            i.putExtra("com.termux.RUN_COMMAND_ARGUMENTS", new String[]{"--port","9550"});
            i.putExtra("com.termux.RUN_COMMAND_WORKDIR",
                "/data/data/com.termux/files/home/bumi_app");
            startService(i);
            statusText.setText("Termux service triggered, waiting...");
            statusText.setTextColor(Color.parseColor("#4caf50"));
        } catch (Exception e) {
            // Fallback: open Termux
            statusText.setText("Please open Termux and run: ./bumi_app/b");
            statusText.setTextColor(Color.parseColor("#ff9800"));
            try {
                Intent launch = getPackageManager().getLaunchIntentForPackage("com.termux");
                if (launch != null) startActivity(launch);
            } catch (Exception e2) {}
        }
        retryCount = 0;
    }

    private void startPoll() {
        pollRunnable = new Runnable() {
            @Override
            public void run() {
                if (!isServerRunning()) {
                    retryCount++;
                    if (retryCount == 1) {
                        statusText.setText("Server not running. Tap button to start, or open Termux first.");
                        statusText.setTextColor(Color.parseColor("#ff9800"));
                        progressBar.setVisibility(android.view.View.GONE);
                    }
                    if (retryCount < MAX_RETRIES) {
                        handler.postDelayed(this, 2000);
                    }
                } else {
                    progressBar.setVisibility(android.view.View.GONE);
                    statusText.setText("Bumi Connected");
                    statusText.setTextColor(Color.parseColor("#4caf50"));
                    webView.loadUrl("http://localhost:9550");
                }
            }
        };
        handler.postDelayed(pollRunnable, 1000);
    }

    private boolean isServerRunning() {
        try {
            URL url = new URL("http://localhost:9550/h");
            HttpURLConnection c = (HttpURLConnection) url.openConnection();
            c.setConnectTimeout(500);
            c.setReadTimeout(500);
            int code = c.getResponseCode();
            c.disconnect();
            return code == 200;
        } catch (Exception e) {
            return false;
        }
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (webView != null) { webView.destroy(); webView = null; }
        if (handler != null) handler.removeCallbacksAndMessages(null);
    }
}
