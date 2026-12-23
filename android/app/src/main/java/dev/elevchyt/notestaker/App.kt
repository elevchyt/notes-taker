package dev.elevchyt.notestaker

import android.app.Application

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        Backend.init(this)
        NoteService.createChannel(this)
    }
}
