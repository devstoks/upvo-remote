// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import android.content.Context
import android.os.Build
import java.io.File

/** Private to the app, and never in backups (see the manifest's allowBackup) */
class OrbitPreferences(private val context: Context): OrbitStore
{
	private val preferences = context.getSharedPreferences("orbit", Context.MODE_PRIVATE)

	private fun set(key: String, value: String?) = preferences.edit().putString(key, value).apply()

	override var host: String?
		get() = preferences.getString("host", null)
		set(value) = set("host", value)
	override var homeKey: String?
		get() = preferences.getString("home_key", null)
		set(value) = set("home_key", value)
	override var awayKey: String?
		get() = preferences.getString("away_key", null)
		set(value) = set("away_key", value)
	override var linkKey: String?
		get() = preferences.getString("link_key", null)
		set(value) = set("link_key", value)
	override var identity: String?
		get() = preferences.getString("identity", null)
		set(value) = set("identity", value)
	override var localOnly: Boolean
		get() = preferences.getBoolean("local_only", false)
		set(value) = preferences.edit().putBoolean("local_only", value).apply()
	/** MacAddress value of the console's registration in the database, -1 for none */
	var mac: Long
		get() = preferences.getLong("mac", -1)
		set(value) = preferences.edit().putLong("mac", value).apply()

	fun engine() = NativeLink.engine(File(context.filesDir, "orbit-link").absolutePath, Build.MODEL ?: "Android")

	/** The lease for a stream to this address, which connect() returned */
	fun lease(address: String): OrbitLease
	{
		val away = address == OrbitFlow.LOOPBACK
		return OrbitLease(OrbitRoute(address, (if(away) awayKey else homeKey) ?: "", away), identity)
	}
}
