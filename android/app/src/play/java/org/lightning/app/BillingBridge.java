package org.lightning.app;

import android.app.Activity;
import com.android.billingclient.api.BillingClient;
import com.android.billingclient.api.BillingClientStateListener;
import com.android.billingclient.api.BillingFlowParams;
import com.android.billingclient.api.BillingResult;
import com.android.billingclient.api.PendingPurchasesParams;
import com.android.billingclient.api.ProductDetails;
import com.android.billingclient.api.Purchase;
import com.android.billingclient.api.QueryProductDetailsParams;
import com.android.billingclient.api.QueryPurchasesParams;
import com.android.billingclient.api.UnfetchedProduct;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Themes sold with Google Play Billing, in the Play build only (src/play; NF-11B3). Python (AndroidBilling in
 * lightning_android.py) asks for prices, starts a purchase and reads what the person owns; it sends each purchase
 * token to the store's redeem-play function, which asks Google, acknowledges it and returns the signed licence the
 * app keeps as today. Product ids are the theme ids (papyrus, dendera, ...). A purchase carries the buying profile's id
 * as Play's obfuscated profile id, for the record only: one purchase per person (NF-10H), so every profile opened with
 * that Google account gets its own licence from the same purchase, up to 10. Nothing here decides
 * ownership: only the store's signed licence does. Prices and purchases are asked in the background, so they wait long
 * enough for a slow connection; Buy holds a page, so it waits only {@link #BUY_MS}. When no price comes, `problem` says
 * at which step and with which of Google's codes (docs/google-play.md lists them).
 */
public final class BillingBridge {
    private static final long WAIT_MS = 10000;
    private static final long BUY_MS = 4000;
    private static volatile BillingClient client;
    private static final Map<String, ProductDetails> products = new ConcurrentHashMap<>();
    private static volatile List<Purchase> owned = Collections.emptyList();
    private static volatile String lastResult = "";
    private static volatile CountDownLatch connecting;  // the connection being made, shared by whoever needs it
    private static volatile String connection = "";  // how the last connection failed
    private static volatile String problem = "";

    private BillingBridge() {}

    private static BillingClient ready(Activity activity, long wait) throws InterruptedException {
        BillingClient current;
        CountDownLatch connected;
        synchronized (BillingBridge.class) {
            if (client == null) {
                client = BillingClient.newBuilder(activity.getApplicationContext())
                        .setListener(BillingBridge::updated)
                        .enablePendingPurchases(PendingPurchasesParams.newBuilder().enableOneTimeProducts().build())
                        .build();
            }
            current = client;
            if (current.isReady()) return current;
            connected = connecting;
            if (connected == null) {  // Play refuses a second connection while the first is still being made
                connected = new CountDownLatch(1);
                connecting = connected;
                connect(current, connected);
            }
        }
        if (!connected.await(wait, TimeUnit.MILLISECONDS)) {
            synchronized (BillingBridge.class) {
                if (connecting == connected) {  // never answered: the next call starts clean
                    connection = "T";
                    connecting = null;
                    client = null;
                    current.endConnection();
                }
            }
        }
        return current;
    }

    private static void connect(BillingClient current, CountDownLatch connected) {
        current.startConnection(new BillingClientStateListener() {
            @Override
            public void onBillingSetupFinished(BillingResult result) {
                synchronized (BillingBridge.class) {
                    if (connecting == connected) {
                        connection = String.valueOf(result.getResponseCode());
                        connecting = null;
                    }
                }
                connected.countDown();
            }

            @Override
            public void onBillingServiceDisconnected() {
                // The next call connects again.
            }
        });
    }

    /** Whether Play Billing answers on this phone (a phone without the Play Store has none). */
    public static boolean available() {
        Activity activity = MainActivity.current;
        if (activity == null) return false;
        try {
            return ready(activity, BUY_MS).isReady();
        } catch (InterruptedException stopped) {
            Thread.currentThread().interrupt();
            return false;
        }
    }

    /** Play's own price for each product id, formatted in the person's currency: JSON {"papyrus": "EGP 99.99"}. */
    public static String prices(String idsJson) {
        JSONObject out = new JSONObject();
        Activity activity = MainActivity.current;
        problem = activity == null ? "A" : "";
        if (activity == null) return out.toString();
        try {
            JSONArray ids = new JSONArray(idsJson);
            List<QueryProductDetailsParams.Product> list = new ArrayList<>();
            for (int i = 0; i < ids.length(); i++) {
                list.add(QueryProductDetailsParams.Product.newBuilder().setProductId(ids.getString(i))
                        .setProductType(BillingClient.ProductType.INAPP).build());
            }
            if (list.isEmpty()) return out.toString();
            BillingClient billing = ready(activity, WAIT_MS);
            if (!billing.isReady()) {
                problem = "C" + connection;
                return out.toString();
            }
            AtomicReference<String> answer = new AtomicReference<>("QT");
            CountDownLatch done = new CountDownLatch(1);
            billing.queryProductDetailsAsync(QueryProductDetailsParams.newBuilder().setProductList(list).build(),
                    (result, details) -> {
                        if (result.getResponseCode() == BillingClient.BillingResponseCode.OK) {
                            for (ProductDetails item : details.getProductDetailsList()) products.put(item.getProductId(), item);
                        }
                        StringBuilder said = new StringBuilder("Q").append(result.getResponseCode());
                        for (UnfetchedProduct missing : details.getUnfetchedProductList()) {
                            said.append(' ').append(missing.getProductId()).append('=').append(missing.getStatusCode());
                        }
                        answer.set(said.toString());
                        done.countDown();
                    });
            done.await(WAIT_MS, TimeUnit.MILLISECONDS);
            problem = answer.get();
            for (int i = 0; i < ids.length(); i++) {
                ProductDetails item = products.get(ids.getString(i));
                if (item != null && item.getOneTimePurchaseOfferDetails() != null) {
                    out.put(item.getProductId(), item.getOneTimePurchaseOfferDetails().getFormattedPrice());
                }
            }
        } catch (JSONException ignored) {
            // never for these plain strings
        } catch (InterruptedException stopped) {
            Thread.currentThread().interrupt();
        }
        return out.toString();
    }

    /**
     * How the last question about prices went: "A" no window, "C3" the connection ended with Google's code 3, "Q12" the
     * question did, "CT" or "QT" no answer in time. "Q0 nile=3" is an answer without nile: Google's reason 3.
     */
    public static String problem() {
        return problem;
    }

    /** Opens Play's purchase sheet for one theme, for this profile. False when Play cannot show it now. */
    public static boolean buy(String productId, String profileId) {
        Activity activity = MainActivity.current;
        ProductDetails item = products.get(productId);
        if (activity == null || item == null) return false;
        BillingClient billing;
        try {
            billing = ready(activity, BUY_MS);  // Play drops an idle connection: connect again instead of refusing Buy
        } catch (InterruptedException stopped) {
            Thread.currentThread().interrupt();
            return false;
        }
        if (!billing.isReady()) return false;
        BillingFlowParams params = BillingFlowParams.newBuilder()
                .setProductDetailsParamsList(Collections.singletonList(
                        BillingFlowParams.ProductDetailsParams.newBuilder().setProductDetails(item).build()))
                .setObfuscatedProfileId(profileId)
                .build();
        activity.runOnUiThread(() -> billing.launchBillingFlow(activity, params));
        return true;
    }

    /** What Play says this Google account owns (bought, or still pending): JSON [{product, token, state}]. */
    public static String purchases() {
        Activity activity = MainActivity.current;
        if (activity != null) {
            try {
                BillingClient billing = ready(activity, WAIT_MS);
                if (billing.isReady()) {
                    CountDownLatch done = new CountDownLatch(1);
                    billing.queryPurchasesAsync(QueryPurchasesParams.newBuilder()
                            .setProductType(BillingClient.ProductType.INAPP).build(), (result, list) -> {
                                if (result.getResponseCode() == BillingClient.BillingResponseCode.OK) owned = list;
                                done.countDown();
                            });
                    done.await(WAIT_MS, TimeUnit.MILLISECONDS);
                }
            } catch (InterruptedException stopped) {
                Thread.currentThread().interrupt();
            }
        }
        JSONArray out = new JSONArray();
        for (Purchase purchase : owned) {
            for (String product : purchase.getProducts()) {
                try {
                    out.put(new JSONObject().put("product", product).put("token", purchase.getPurchaseToken())
                            .put("state", purchase.getPurchaseState() == Purchase.PurchaseState.PURCHASED ? "purchased"
                                    : purchase.getPurchaseState() == Purchase.PurchaseState.PENDING ? "pending" : "unknown"));
                } catch (JSONException ignored) {
                    // never for these plain strings
                }
            }
        }
        return out.toString();
    }

    /** How the last purchase sheet ended: "ok", "cancelled", "error" or "" (none since the last call). */
    public static String takeResult() {
        String result = lastResult;
        lastResult = "";
        return result;
    }

    private static void updated(BillingResult result, List<Purchase> list) {
        int code = result.getResponseCode();
        lastResult = code == BillingClient.BillingResponseCode.OK ? "ok"
                : code == BillingClient.BillingResponseCode.USER_CANCELED ? "cancelled" : "error";
        if (code == BillingClient.BillingResponseCode.OK && list != null) {
            List<Purchase> merged = new ArrayList<>(owned);
            merged.addAll(list);
            owned = merged;
        }
        Activity activity = MainActivity.current;
        if (activity instanceof MainActivity) ((MainActivity) activity).openPath("/settings?play=1");  // unlock now
    }
}
