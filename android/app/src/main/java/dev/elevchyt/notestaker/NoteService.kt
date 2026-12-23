package dev.elevchyt.notestaker

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat

/**
 * Keeps the app working while the screen is off. A foreground service is what lets Android leave
 * the microphone open and the process alive; the wake lock keeps the CPU from sleeping between
 * chunks. It runs while there is a recording, unfinished notes or a download, and shows a
 * notification with a timer and a Stop button.
 */
class NoteService : Service() {
    private var wakeLock: PowerManager.WakeLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) Thread { Backend.stop() }.start()
        show()
        return START_NOT_STICKY
    }

    private fun show() {
        val recording = Backend.recording != null
        val type = when {
            Build.VERSION.SDK_INT < Build.VERSION_CODES.Q -> 0
            recording && Build.VERSION.SDK_INT >= Build.VERSION_CODES.R -> ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
            else -> ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC
        }
        try {
            ServiceCompat.startForeground(this, NOTIFICATION, notification(this), type)
        } catch (e: Exception) {
            Log.e("NotesTaker", "Could not go to the foreground", e)
        }
        if (recording || Backend.busy != null) hold() else finish()
    }

    private fun hold() {
        if (wakeLock?.isHeld == true) return
        wakeLock = getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "NotesTaker:work").apply { acquire() }
    }

    private fun finish() {
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    // Android 15 allows six hours a day of background work that is not recording.
    override fun onTimeout(startId: Int, fgsType: Int) = finish()

    override fun onDestroy() {
        wakeLock?.takeIf { it.isHeld }?.release()
        instance = null
    }

    override fun onCreate() {
        instance = this
    }

    companion object {
        private const val NOTIFICATION = 1
        private const val CHANNEL = "work"
        private const val ACTION_STOP = "stop"
        private val main = Handler(Looper.getMainLooper())
        private var instance: NoteService? = null // main thread only

        /** Starts, updates or ends the service to match what [Backend] is doing. Any thread. */
        fun sync(context: Context) {
            main.post {
                val running = instance
                if (running != null) {
                    running.show()
                } else if (Backend.recording != null || Backend.busy != null) {
                    try {
                        ContextCompat.startForegroundService(context, Intent(context, NoteService::class.java))
                    } catch (e: Exception) {
                        // Not allowed from the background; the work itself goes on.
                        Log.w("NotesTaker", "Could not start the service", e)
                    }
                }
            }
        }

        fun createChannel(context: Context) {
            val channel = NotificationChannel(CHANNEL, "Recording and notes", NotificationManager.IMPORTANCE_LOW)
            context.getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }

        private fun notification(context: Context): Notification {
            val open = PendingIntent.getActivity(
                context, 0, Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
                PendingIntent.FLAG_IMMUTABLE,
            )
            val recording = Backend.recording != null
            return NotificationCompat.Builder(context, CHANNEL)
                .setSmallIcon(R.drawable.ic_mic)
                .setColor(0xFF22C55E.toInt())
                .setContentTitle(if (recording) "Recording" else Backend.busy ?: "NotesTaker")
                .setContentText(if (recording) "Keeps going with the screen off" else "You can leave the app")
                .setContentIntent(open)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE)
                .apply {
                    if (recording) {
                        setUsesChronometer(true)
                        setWhen(System.currentTimeMillis() - Backend.elapsedSeconds() * 1000)
                        val stop = Intent(context, NoteService::class.java).setAction(ACTION_STOP)
                        addAction(
                            0, "Stop",
                            PendingIntent.getService(context, 1, stop, PendingIntent.FLAG_IMMUTABLE),
                        )
                    }
                }
                .build()
        }
    }
}
