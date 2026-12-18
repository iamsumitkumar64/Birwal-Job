"use client";

import { useEffect, useState } from "react";
import NextLink from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  AppBar,
  Badge,
  Box,
  Button,
  CircularProgress,
  Divider,
  Drawer,
  IconButton,
  LinearProgress,
  List,
  ListItem,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Toolbar,
  Typography,
} from "@mui/material";
import MenuIcon from "@mui/icons-material/Menu";
import SearchIcon from "@mui/icons-material/ManageSearch";
import PeopleIcon from "@mui/icons-material/PeopleAlt";
import SendIcon from "@mui/icons-material/SendOutlined";
import ActivityIcon from "@mui/icons-material/Timeline";
import SettingsIcon from "@mui/icons-material/SettingsOutlined";
import LogoutIcon from "@mui/icons-material/Logout";
import { AuthScreen } from "@/component/auth-screen";
import { useAppContext } from "./app-context";
import styles from "./app-shell.module.css";

const NAV_ITEMS = [
  { label: "Find Emails", value: "/", icon: <SearchIcon fontSize="small" /> },
  {
    label: "Contacts",
    value: "/leads",
    icon: <PeopleIcon fontSize="small" />,
  },
  {
    label: "Write & Send",
    value: "/outreach",
    icon: <SendIcon fontSize="small" />,
  },
  {
    label: "Sending Status",
    value: "/activity",
    icon: <ActivityIcon fontSize="small" />,
  },
  {
    label: "Profile & Setup",
    value: "/settings",
    icon: <SettingsIcon fontSize="small" />,
  },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, setUser, checking, outreachStatus, signOut } = useAppContext();
  const pathname = usePathname();
  const router = useRouter();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [pendingPath, setPendingPath] = useState<string | null>(null);

  useEffect(() => {
    setPendingPath(null);
  }, [pathname]);

  const queueCount = outreachStatus
    ? (outreachStatus.pending ?? 0) + (outreachStatus.locked ?? 0)
    : 0;

  if (checking) {
    return (
      <div className={styles.loadingCenter}>
        <CircularProgress size={28} />
      </div>
    );
  }

  if (!user) {
    return <AuthScreen onSuccess={setUser} />;
  }

  const effectivePath = pendingPath ?? pathname;
  const activeTab =
    NAV_ITEMS.find((n) =>
      n.value !== "/" ? effectivePath.startsWith(n.value) : effectivePath === "/",
    )?.value ?? "/";

  const isNavigating = pendingPath !== null && pendingPath !== pathname;

  function handleDrawerNav(path: string) {
    setDrawerOpen(false);
    if (path !== pathname) {
      setPendingPath(path);
    }
    router.push(path);
  }

  return (
    <div className={styles.shell}>
      <AppBar position="sticky" elevation={0} className={styles.appBar}>
        <Toolbar className={styles.toolbar}>
          <div className={styles.navLeft}>
            <NextLink
              href="/"
              style={{ textDecoration: "none" }}
              onClick={() => {
                if (pathname !== "/") setPendingPath("/");
              }}
            >
              <span className={styles.brand}>TJob</span>
            </NextLink>

            <nav className={styles.desktopTabs} aria-label="Main navigation">
              {NAV_ITEMS.map((item) => {
                const isActive = activeTab === item.value;
                return (
                  <Button
                    key={item.value}
                    component={NextLink}
                    href={item.value}
                    onClick={() => {
                      if (item.value !== pathname) {
                        setPendingPath(item.value);
                      }
                    }}
                    className={`${styles.navPill} ${isActive ? styles.navPillActive : ""}`}
                    startIcon={
                      item.value === "/activity" && queueCount > 0 ? (
                        <Badge
                          badgeContent={queueCount}
                          color="warning"
                          max={99}
                        >
                          {item.icon}
                        </Badge>
                      ) : (
                        item.icon
                      )
                    }
                  >
                    {item.label}
                  </Button>
                );
              })}
            </nav>
          </div>

          <div className={styles.navRight}>
            <Typography className={styles.userEmail}>{user.email}</Typography>
            <Button
              size="small"
              color="inherit"
              sx={{ textTransform: "none", fontSize: "0.8rem" }}
              onClick={signOut}
            >
              Sign out
            </Button>

            <IconButton
              className={styles.mobileMenuBtn}
              edge="end"
              onClick={() => setDrawerOpen(true)}
              aria-label="open navigation"
            >
              <MenuIcon />
            </IconButton>
          </div>
        </Toolbar>
        {isNavigating && <LinearProgress className={styles.routeProgress} />}
      </AppBar>

      <Drawer
        anchor="right"
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
      >
        <Box sx={{ width: 260, pt: 1 }}>
          <Typography
            variant="subtitle2"
            sx={{ px: 2, py: 1, fontWeight: 700, letterSpacing: "-0.01em" }}
          >
            TJob
          </Typography>
          <Divider />
          <List dense>
            {NAV_ITEMS.map((item) => (
              <ListItem key={item.value} disablePadding>
                <ListItemButton
                  selected={
                    item.value !== "/"
                      ? pathname.startsWith(item.value)
                      : pathname === "/"
                  }
                  onClick={() => handleDrawerNav(item.value)}
                  className={styles.drawerItem}
                >
                  <ListItemIcon sx={{ minWidth: 36 }}>
                    {item.value === "/activity" && queueCount > 0 ? (
                      <Badge badgeContent={queueCount} color="warning" max={99}>
                        {item.icon}
                      </Badge>
                    ) : (
                      item.icon
                    )}
                  </ListItemIcon>
                  <ListItemText primary={item.label} />
                </ListItemButton>
              </ListItem>
            ))}
          </List>
          <Divider />
          <List dense>
            <ListItem disablePadding>
              <ListItemButton
                onClick={() => {
                  setDrawerOpen(false);
                  signOut();
                }}
              >
                <ListItemIcon sx={{ minWidth: 36 }}>
                  <LogoutIcon fontSize="small" />
                </ListItemIcon>
                <ListItemText primary="Sign out" />
              </ListItemButton>
            </ListItem>
          </List>
          <Typography
            variant="caption"
            sx={{ display: "block", px: 2, py: 1, color: "text.secondary" }}
          >
            {user.email}
          </Typography>
        </Box>
      </Drawer>

      <main className={styles.main}>{children}</main>
    </div>
  );
}
