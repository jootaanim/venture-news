package io.github.jootaanim.venturenews;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout;

/**
 * 사이트(https://jootaanim.github.io/venture-news/)를 앱 화면에 띄운다.
 * - 사이트 안의 주소는 앱 안에서, 기관 공고·뉴스 원문 등 다른 주소는 휴대폰 브라우저로 연다.
 * - 화면을 아래로 당기면 새로고침, 뒤로 가기는 앱 안 이전 화면으로.
 */
public class MainActivity extends Activity {
    static final String HOME = "https://jootaanim.github.io/venture-news/";
    static final String HOST = "jootaanim.github.io";
    static final String PATH = "/venture-news";

    private WebView web;
    private SwipeRefreshLayout swipe;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        web = new WebView(this);
        swipe = new SwipeRefreshLayout(this);
        swipe.addView(web);
        swipe.setBackgroundColor(Color.WHITE);
        swipe.setColorSchemeColors(Color.rgb(255, 72, 0));
        setContentView(swipe);

        // Android 15부터 화면이 상태바 아래까지 그려지므로, 상태바·내비게이션바 만큼 여백을 준다.
        ViewCompat.setOnApplyWindowInsetsListener(swipe, (v, insets) -> {
            Insets b = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            v.setPadding(b.left, b.top, b.right, b.bottom);
            return WindowInsetsCompat.CONSUMED;
        });

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);
        s.setUserAgentString(s.getUserAgentString() + " VentureNewsApp/1.0");

        // 페이지가 맨 위에 있을 때만 당겨서 새로고침.
        swipe.setOnChildScrollUpCallback((parent, child) -> web.getScrollY() > 0);
        swipe.setOnRefreshListener(() -> {
            String u = web.getUrl();
            if (u == null || u.startsWith("data:") || u.startsWith("about:")) web.loadUrl(HOME);
            else web.reload();
        });

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
                Uri u = req.getUrl();
                if (isSite(u)) return false;
                openOutside(u);
                return true;
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                swipe.setRefreshing(false);
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest req, WebResourceError err) {
                if (!req.isForMainFrame()) return;
                swipe.setRefreshing(false);
                view.loadDataWithBaseURL(null,
                        "<html><head><meta name='viewport' content='width=device-width,initial-scale=1'></head>"
                                + "<body style='font-family:sans-serif;padding:32px;text-align:center'>"
                                + "<h3>인터넷에 연결할 수 없습니다</h3>"
                                + "<p>연결을 확인한 뒤 화면을 아래로 당기거나 아래 버튼을 누르세요.</p>"
                                + "<p><a href='" + HOME + "' style='display:inline-block;padding:12px 20px;"
                                + "background:#000;color:#fff;text-decoration:none'>다시 시도</a></p></body></html>",
                        "text/html", "utf-8", null);
            }
        });
        // 첨부파일 등 내려받기 링크는 브라우저에 맡긴다.
        web.setDownloadListener((url, ua, cd, mime, len) -> openOutside(Uri.parse(url)));

        if (saved != null) web.restoreState(saved);
        else web.loadUrl(HOME);
    }

    static boolean isSite(Uri u) {
        String p = u.getPath() == null ? "" : u.getPath();
        return "https".equals(u.getScheme()) && HOST.equals(u.getHost()) && p.startsWith(PATH);
    }

    void openOutside(Uri u) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, u));
        } catch (ActivityNotFoundException ignored) {
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        if (web != null) {
            swipe.removeView(web);
            web.destroy();
        }
        super.onDestroy();
    }
}
