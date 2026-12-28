// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import android.app.Activity
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.os.Build
import android.os.Bundle
import android.widget.Toast
import com.metallic.chiaki.R
import java.io.File

/** Hands a downloaded update to Android, which asks the person and accepts only this app's own signature */
object UpdateInstaller
{
	/** Blocks while the file is handed over; Android then answers [UpdateActivity] */
	fun install(context: Context, file: File)
	{
		val installer = context.packageManager.packageInstaller
		val parameters = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
		parameters.setAppPackageName(context.packageName)
		val number = installer.createSession(parameters)
		installer.openSession(number).use { session ->
			session.openWrite("upvo", 0, file.length()).use { out ->
				file.inputStream().use { it.copyTo(out) }
				session.fsync(out)
			}
			// Android fills in its answer, so it has to be able to change this
			val flags = PendingIntent.FLAG_UPDATE_CURRENT or (if(Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
			session.commit(PendingIntent.getActivity(context, number, Intent(context, UpdateActivity::class.java), flags).intentSender)
		}
	}
}

/** Shows Android's question about an update. Not exported: only Android's answer to this app reaches it. */
class UpdateActivity: Activity()
{
	override fun onCreate(savedInstanceState: Bundle?)
	{
		super.onCreate(savedInstanceState)
		when(intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE))
		{
			PackageInstaller.STATUS_PENDING_USER_ACTION ->
				@Suppress("DEPRECATION")
				intent.getParcelableExtra<Intent>(Intent.EXTRA_INTENT)?.let { startActivity(it) }
			PackageInstaller.STATUS_SUCCESS -> { }
			else -> Toast.makeText(this, R.string.update_refused, Toast.LENGTH_LONG).show()
		}
		finish()
	}
}
